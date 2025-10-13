from fastmcp import FastMCP
from fhir_validator import (
    load_consolidated_fhir_schema,
    compile_fhir_schema,
    validate_fhir_resource,
)
import httpx
import json
import os
import argparse
from typing import Any
from dotenv import load_dotenv

# Parse command line arguments
parser = argparse.ArgumentParser(description='FHIR MCP Server')
parser.add_argument('--env-file', type=str, help='Path to environment file to load')
args, unknown = parser.parse_known_args()

# Load environment variables from .env file only if --env-file flag is provided
if args.env_file:
    load_dotenv(args.env_file)

# Configuration from environment variables
FHIR_BASE_URL = os.getenv("FHIR_BASE_URL", "http://localhost:8080/fhir")
FHIR_ALLOW_READ = os.getenv("FHIR_ALLOW_READ", "true").lower() == "true"
FHIR_ALLOW_WRITE = os.getenv("FHIR_ALLOW_WRITE", "true").lower() == "true"
FHIR_AUTH_TOKEN = os.getenv("FHIR_AUTH_TOKEN", "")

# HTTP Methods configuration (takes precedence over ALLOW_READ/ALLOW_WRITE)
# Format: comma-separated list like "GET,POST,PUT" or empty for default behavior
FHIR_ALLOWED_METHODS = os.getenv("FHIR_ALLOWED_METHODS", "")
_allowed_methods_set = (
    set(m.strip().upper() for m in FHIR_ALLOWED_METHODS.split(",") if m.strip())
    if FHIR_ALLOWED_METHODS
    else None
)

mcp = FastMCP("FHIR MCP Server")

# Load and compile FHIR validator schema
try:
    fhir_schema = load_consolidated_fhir_schema()
    compiled_validator = compile_fhir_schema(fhir_schema)
except Exception as e:
    # If schema loading fails, set to None and validation will be skipped
    compiled_validator = None
    print(f"Warning: Could not load FHIR schema: {e}")


def is_http_method_allowed(method: str) -> bool:
    """
    Check if an HTTP method is allowed based on configuration.

    Priority:
    1. If FHIR_ALLOWED_METHODS is set, use that (most specific)
    2. Otherwise, fall back to FHIR_ALLOW_READ/WRITE (legacy)
    """
    method = method.upper()

    # If specific methods are configured, use those
    if _allowed_methods_set is not None:
        return method in _allowed_methods_set

    # Otherwise, fall back to read/write permissions
    if method == "GET":
        return FHIR_ALLOW_READ
    elif method in ["POST", "PUT", "PATCH", "DELETE"]:
        return FHIR_ALLOW_WRITE
    else:
        return False


def get_fhir_headers(builder_id: str | None = None) -> dict[str, str]:
    """Get headers for FHIR API requests."""
    headers = {
        "Content-Type": "application/fhir+json",
        "Accept": "application/fhir+json",
    }
    if FHIR_AUTH_TOKEN:
        headers["Authorization"] = f"Bearer {FHIR_AUTH_TOKEN}"
    if builder_id:
        headers["Zus-Account"] = builder_id
    return headers


def calculate_name_similarity(patient_name: dict, search_first: str, search_last: str) -> float:
    """
    Calculate similarity score between patient name and search terms.
    
    Args:
        patient_name: FHIR name object from Patient resource
        search_first: First name being searched for
        search_last: Last name being searched for
        
    Returns:
        Similarity score between 0.0 and 1.0 (higher is better match)
    """
    if not patient_name:
        return 0.0
    
    # Extract name components
    given_names = patient_name.get("given", [])
    family_name = patient_name.get("family", "")
    
    # Convert to lowercase for case-insensitive comparison
    search_first_lower = search_first.lower().strip()
    search_last_lower = search_last.lower().strip()
    family_lower = family_name.lower().strip()
    
    # Calculate family name similarity (exact match gets highest score)
    family_score = 1.0 if family_lower == search_last_lower else 0.0
    
    # Calculate given name similarity
    given_score = 0.0
    if given_names:
        # Check for exact match in any given name
        for given in given_names:
            if given.lower().strip() == search_first_lower:
                given_score = 1.0
                break
        
        # If no exact match, check for partial matches
        if given_score == 0.0:
            for given in given_names:
                given_lower = given.lower().strip()
                # Check for partial matches - allow shorter names to match longer ones
                # This allows "John" to match "Johnny" when there's no exact match
                if (search_first_lower in given_lower and len(search_first_lower) >= 3) or \
                   (given_lower in search_first_lower and len(given_lower) >= 3):
                    given_score = 0.7  # Partial match score
                    break
    
    # Weighted combination: family name is more important
    total_score = (family_score * 0.6) + (given_score * 0.4)
    return total_score


@mcp.tool()
async def write_fhir_resource(resource: dict[str, Any], builder_id: str | None = None) -> str:
    """
    Write a FHIR resource to the FHIR server.

    This tool:
    1. Validates the FHIR resource using fhir-validator
    2. Determines the appropriate endpoint based on resource type
    3. POSTs the resource to the FHIR server
    4. Returns validation errors or server errors for correction

    Args:
        resource: A FHIR resource as a JSON object (dict)
        builder_id: Optional Zus customer/builder ID (string) to create the resource in that builder's space

    Returns:
        A status message indicating success or detailed error information
    """
    # Determine if this is a create or update first to check permissions
    resource_id = resource.get("id")
    method = "PUT" if resource_id else "POST"

    # Check if the HTTP method is allowed
    if not is_http_method_allowed(method):
        if _allowed_methods_set is not None:
            return f"Error: HTTP method {method} is not allowed. Allowed methods: {', '.join(sorted(_allowed_methods_set))}"
        else:
            return "Error: Write operations are not allowed. Set FHIR_ALLOW_WRITE=true to enable."

    # Validate the resource first
    if compiled_validator:
        try:
            is_valid, error_message = validate_fhir_resource(
                resource, compiled_validator
            )

            if not is_valid:
                return f"Validation failed:\n{error_message}"

        except Exception as e:
            return f"Validation error: {str(e)}"

    # Extract resource type
    resource_type = resource.get("resourceType")
    if not resource_type:
        return "Error: Resource must have a 'resourceType' field"

    # Build the endpoint URL
    if resource_id:
        # Update operation (PUT)
        url = f"{FHIR_BASE_URL}/{resource_type}/{resource_id}"
    else:
        # Create operation (POST)
        url = f"{FHIR_BASE_URL}/{resource_type}"

    # Send the request to FHIR server
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.request(
                method=method, url=url, json=resource, headers=get_fhir_headers(builder_id)
            )

            # Handle different response codes
            if response.status_code in [200, 201]:
                # Success
                if FHIR_ALLOW_READ:
                    # Return the full response if read is allowed
                    response_data = response.json()
                    created_id = response_data.get("id", resource_id)
                    return f"Success: {resource_type} resource {method.lower()}d successfully.\nID: {created_id}\n\nResponse:\n{json.dumps(response_data, indent=2)}"
                else:
                    # Only return confirmation without resource data
                    created_id = resource_id or "(created)"
                    return f"Success: {resource_type} resource {method.lower()}d successfully.\nID: {created_id}"

            elif response.status_code == 400:
                # Bad request - return details for fixing
                try:
                    error_data = response.json()
                    return f"Server validation error (400):\n{json.dumps(error_data, indent=2)}"
                except:
                    return f"Server validation error (400): {response.text}"

            elif response.status_code == 404:
                if method == "PUT":
                    return f"Error: Resource {resource_type}/{resource_id} not found. Use POST to create a new resource."
                else:
                    return f"Error: Endpoint {url} not found. Verify the resource type is correct."

            elif response.status_code == 401:
                return (
                    "Error: Authentication failed. Check FHIR_AUTH_TOKEN configuration."
                )

            elif response.status_code == 403:
                return "Error: Authorization failed. Insufficient permissions to write this resource."

            elif response.status_code == 422:
                # Unprocessable entity - business rule violation
                try:
                    error_data = response.json()
                    return f"Server business rule error (422):\n{json.dumps(error_data, indent=2)}"
                except:
                    return f"Server business rule error (422): {response.text}"

            else:
                # Other errors
                return f"Server error ({response.status_code}):\n{response.text}"

    except httpx.TimeoutException:
        return f"Error: Request to FHIR server timed out after 30 seconds"

    except httpx.RequestError as e:
        return f"Error connecting to FHIR server: {str(e)}\nVerify FHIR_BASE_URL is correct: {FHIR_BASE_URL}"

    except Exception as e:
        return f"Unexpected error: {str(e)}"


@mcp.tool()
async def read_fhir_resource(resource_type: str, resource_id: str, builder_id: str | None = None) -> str:
    """
    Read a FHIR resource by type and ID from the FHIR server.

    Args:
        resource_type: The FHIR resource type (e.g., "Patient", "Observation")
        resource_id: The ID of the resource to read
        builder_id: Optional Zus customer/builder ID (string) to read from that builder's space

    Returns:
        The FHIR resource as JSON or an error message
    """
    # Check if GET method is allowed
    if not is_http_method_allowed("GET"):
        if _allowed_methods_set is not None:
            return f"Error: HTTP method GET is not allowed. Allowed methods: {', '.join(sorted(_allowed_methods_set))}"
        else:
            return "Error: Read operations are not allowed. Set FHIR_ALLOW_READ=true to enable."

    url = f"{FHIR_BASE_URL}/{resource_type}/{resource_id}"

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(url, headers=get_fhir_headers(builder_id))

            if response.status_code == 200:
                resource_data = response.json()
                return json.dumps(resource_data, indent=2)

            elif response.status_code == 404:
                return f"Error: Resource {resource_type}/{resource_id} not found."

            elif response.status_code == 401:
                return (
                    "Error: Authentication failed. Check FHIR_AUTH_TOKEN configuration."
                )

            elif response.status_code == 403:
                return "Error: Authorization failed. Insufficient permissions to read this resource."

            else:
                return f"Server error ({response.status_code}):\n{response.text}"

    except httpx.TimeoutException:
        return f"Error: Request to FHIR server timed out after 30 seconds"

    except httpx.RequestError as e:
        return f"Error connecting to FHIR server: {str(e)}\nVerify FHIR_BASE_URL is correct: {FHIR_BASE_URL}"

    except Exception as e:
        return f"Unexpected error: {str(e)}"


@mcp.tool()
async def search_fhir_resources(
    resource_type: str, search_params: dict[str, str] | None = None, builder_id: str | None = None
) -> str:
    """
    Search for FHIR resources using query parameters.

    Args:
        resource_type: The FHIR resource type to search (e.g., "Patient", "Observation")
        search_params: Optional dictionary of search parameters (e.g., {"name": "Smith", "gender": "female"})
        builder_id: Optional Zus customer/builder ID (string) to search in that builder's space

    Returns:
        A FHIR Bundle containing matching resources or an error message
    """
    # Check if GET method is allowed
    if not is_http_method_allowed("GET"):
        if _allowed_methods_set is not None:
            return f"Error: HTTP method GET is not allowed. Allowed methods: {', '.join(sorted(_allowed_methods_set))}"
        else:
            return "Error: Read operations are not allowed. Set FHIR_ALLOW_READ=true to enable."

    url = f"{FHIR_BASE_URL}/{resource_type}"

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                url, params=search_params or {}, headers=get_fhir_headers(builder_id)
            )

            if response.status_code == 200:
                bundle_data = response.json()
                total = bundle_data.get("total", 0)
                entries = bundle_data.get("entry", [])

                result = f"Found {total} {resource_type} resource(s)\n\n"
                result += json.dumps(bundle_data, indent=2)
                return result

            elif response.status_code == 400:
                try:
                    error_data = response.json()
                    return f"Invalid search parameters (400):\n{json.dumps(error_data, indent=2)}"
                except:
                    return f"Invalid search parameters (400): {response.text}"

            elif response.status_code == 401:
                return (
                    "Error: Authentication failed. Check FHIR_AUTH_TOKEN configuration."
                )

            elif response.status_code == 403:
                return "Error: Authorization failed. Insufficient permissions to search resources."

            elif response.status_code == 404:
                return (
                    f"Error: Resource type {resource_type} not found or not supported."
                )

            else:
                return f"Server error ({response.status_code}):\n{response.text}"

    except httpx.TimeoutException:
        return f"Error: Request to FHIR server timed out after 30 seconds"

    except httpx.RequestError as e:
        return f"Error connecting to FHIR server: {str(e)}\nVerify FHIR_BASE_URL is correct: {FHIR_BASE_URL}"

    except Exception as e:
        return f"Unexpected error: {str(e)}"


@mcp.tool()
async def get_patient_zus_upid(
    first_name: str, last_name: str, builder_id: str | None = None
) -> str:
    """
    Get the Zus UPID (Universal Patient ID) for a Patient resource from FHIR server.
    
    Searches for a Patient by first and last name, optionally filtered by builderID,
    then extracts the Zus UPID from the Patient's identifiers.
    
    Args:
        first_name: Patient's first name
        last_name: Patient's last name  
        builder_id: Optional builder ID (string) to filter the search
        
    Returns:
        The Zus UPID value or an error message if not found
    """
    # Check if GET method is allowed
    if not is_http_method_allowed("GET"):
        if _allowed_methods_set is not None:
            return f"Error: HTTP method GET is not allowed. Allowed methods: {', '.join(sorted(_allowed_methods_set))}"
        else:
            return "Error: Read operations are not allowed. Set FHIR_ALLOW_READ=true to enable."

    # Build search parameters
    search_params = {
        "name": f"{first_name} {last_name}"
    }
    
    if builder_id:
        search_params["builderID"] = builder_id

    url = f"{FHIR_BASE_URL}/Patient"

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                url, params=search_params, headers=get_fhir_headers(builder_id)
            )

            if response.status_code == 200:
                bundle_data = response.json()
                entries = bundle_data.get("entry", [])
                
                if not entries:
                    return f"Error: No Patient found with name '{first_name} {last_name}'" + (f" and builderID '{builder_id}'" if builder_id else "")
                
                # Look for Zus UPID in each patient
                zus_upid_system = "https://zusapi.com/fhir/identifier/universal-id"
                found_patients = []
                
                for entry in entries:
                    patient = entry.get("resource", {})
                    patient_id = patient.get("id", "unknown")
                    identifiers = patient.get("identifier", [])
                    patient_name = patient.get("name", [{}])[0] if patient.get("name") else {}
                    
                    # Look for Zus UPID identifier
                    zus_upid = None
                    for identifier in identifiers:
                        if identifier.get("system") == zus_upid_system:
                            zus_upid = identifier.get("value")
                            break
                    
                    if zus_upid:
                        # Calculate name similarity score
                        similarity_score = calculate_name_similarity(patient_name, first_name, last_name)
                        found_patients.append({
                            "patient_id": patient_id,
                            "zus_upid": zus_upid,
                            "name": patient_name,
                            "similarity_score": similarity_score
                        })
                
                if not found_patients:
                    return f"Error: No Zus UPID found for Patient(s) with name '{first_name} {last_name}'" + (f" and builderID '{builder_id}'" if builder_id else "")
                
                if len(found_patients) == 1:
                    return f"Zus UPID: {found_patients[0]['zus_upid']}"
                else:
                    # Multiple patients found, find the best match
                    # Sort by similarity score (highest first)
                    found_patients.sort(key=lambda x: x["similarity_score"], reverse=True)
                    
                    best_match = found_patients[0]
                    best_score = best_match["similarity_score"]
                    
                    # If the best match has a good score (>= 0.5), return it as the primary result
                    if best_score >= 0.5:
                        name_parts = best_match["name"]
                        display_name = ""
                        if name_parts:
                            given = name_parts.get("given", [])
                            family = name_parts.get("family", "")
                            display_name = f" {' '.join(given)} {family}".strip()
                        
                        result = f"Zus UPID: {best_match['zus_upid']} (Best match: {display_name})"
                        
                        # If there are other patients with decent scores, mention them
                        other_matches = [p for p in found_patients[1:] if p["similarity_score"] >= 0.3]
                        if other_matches:
                            result += f"\n\nOther matches found:"
                            for patient in other_matches[:3]:  # Limit to top 3 other matches
                                name_parts = patient["name"]
                                display_name = ""
                                if name_parts:
                                    given = name_parts.get("given", [])
                                    family = name_parts.get("family", "")
                                    display_name = f" {' '.join(given)} {family}".strip()
                                result += f"\n- Patient ID: {patient['patient_id']} ({display_name}) -> Zus UPID: {patient['zus_upid']}"
                        
                        return result
                    else:
                        # No good matches, return all patients
                        result = f"Found {len(found_patients)} Patient(s) with Zus UPID(s) (no clear name match):\n"
                        for patient in found_patients:
                            name_parts = patient["name"]
                            display_name = ""
                            if name_parts:
                                given = name_parts.get("given", [])
                                family = name_parts.get("family", "")
                                display_name = f" {' '.join(given)} {family}".strip()
                            result += f"- Patient ID: {patient['patient_id']} ({display_name}) -> Zus UPID: {patient['zus_upid']}\n"
                        return result

            elif response.status_code == 400:
                try:
                    error_data = response.json()
                    return f"Invalid search parameters (400):\n{json.dumps(error_data, indent=2)}"
                except:
                    return f"Invalid search parameters (400): {response.text}"

            elif response.status_code == 401:
                return (
                    "Error: Authentication failed. Check FHIR_AUTH_TOKEN configuration."
                )

            elif response.status_code == 403:
                return "Error: Authorization failed. Insufficient permissions to search Patient resources."

            elif response.status_code == 404:
                return (
                    "Error: Patient resource type not found or not supported."
                )

            else:
                return f"Server error ({response.status_code}):\n{response.text}"

    except httpx.TimeoutException:
        return f"Error: Request to FHIR server timed out after 30 seconds"

    except httpx.RequestError as e:
        return f"Error connecting to FHIR server: {str(e)}\nVerify FHIR_BASE_URL is correct: {FHIR_BASE_URL}"

    except Exception as e:
        return f"Unexpected error: {str(e)}"


@mcp.tool()
async def get_fhir_config() -> str:
    """
    Get the current FHIR server configuration.

    Returns:
        Current configuration settings
    """
    config = f"""FHIR Server Configuration:
- Base URL: {FHIR_BASE_URL}
- Read Allowed: {FHIR_ALLOW_READ}
- Write Allowed: {FHIR_ALLOW_WRITE}
- Authentication: {"Configured" if FHIR_AUTH_TOKEN else "Not configured"}"""

    if _allowed_methods_set is not None:
        config += f"\n- Allowed HTTP Methods: {', '.join(sorted(_allowed_methods_set))} (overrides Read/Write settings)"
    else:
        config += "\n- Allowed HTTP Methods: Not configured (using Read/Write settings)"

    return config
