# MCP FHIR

An MCP server to securely read and write to a FHIR server API.

This server provides tools for:
- Writing FHIR resources with validation
- Reading FHIR resources by type and ID
- Searching FHIR resources with query parameters
- FHIR validation using the fhir-validator library
- Configurable read/write permissions for security

## Installation

### Prerequisites

- Python 3.13 or higher
- [uv](https://docs.astral.sh/uv/) package manager (recommended)

### Install Dependencies

```bash
# Using uv (recommended)
uv sync

# Or using pip
pip install -e .
```

## Configuration

The server is configured using environment variables. Copy the example configuration:

```bash
cp .env.example .env
```

Then edit `.env` with your settings:

```bash
# Base URL for your FHIR server
FHIR_BASE_URL=http://localhost:8080/fhir

# Allow read operations (returns resource data)
FHIR_ALLOW_READ=true

# Allow write operations
FHIR_ALLOW_WRITE=true

# Optional: Bearer token for authentication
FHIR_AUTH_TOKEN=your-token-here
```

### Configuration Options

- **`FHIR_BASE_URL`**: The base URL of your FHIR server (required)
- **`FHIR_ALLOW_READ`**: Enable/disable read operations (`true`/`false`)
  - When `false`, read tools return error messages
  - When `false`, write operations don't return resource response bodies (only confirmation)
- **`FHIR_ALLOW_WRITE`**: Enable/disable write operations (`true`/`false`)
- **`FHIR_AUTH_TOKEN`**: Bearer token for FHIR server authentication (optional)
- **`FHIR_ALLOWED_METHODS`**: Comma-separated list of allowed HTTP methods (optional, **takes precedence over ALLOW_READ/WRITE**)
  - Format: `"GET,POST,PUT"` or leave empty for default behavior
  - Examples:
    - `GET` - Read-only access
    - `POST,PUT` - Write-only (create and update)
    - `GET,POST` - Read and create only (no updates)
  - When set, this **overrides** `FHIR_ALLOW_READ` and `FHIR_ALLOW_WRITE` settings

## Running the Server

### Development Mode

Run the server in development mode with auto-reload:

```bash
fastmcp dev server.py
```

### Production Mode

Run the server using stdio transport (default for MCP):

```bash
fastmcp run server.py
```

Or directly with Python:

```bash
python -m fastmcp run server.py
```

## Configuring with Claude Desktop

To use this MCP server with Claude Desktop, add it to your Claude Desktop configuration file:

### macOS

Edit `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "fhir": {
      "command": "uv",
      "args": [
        "--directory",
        "/absolute/path/to/mcp-fhir",
        "run",
        "fastmcp",
        "run",
        "server.py"
      ],
      "env": {
        "FHIR_BASE_URL": "https://your-fhir-server.com/fhir",
        "FHIR_ALLOW_READ": "true",
        "FHIR_ALLOW_WRITE": "true",
        "FHIR_AUTH_TOKEN": "your-token-here",
        "FHIR_ALLOWED_METHODS": "GET,POST,PUT"
      }
    }
  }
}
```

### Windows

Edit `%APPDATA%\Claude\claude_desktop_config.json` with similar configuration.

### Linux

Edit `~/.config/Claude/claude_desktop_config.json` with similar configuration.

After editing the config file, restart Claude Desktop for the changes to take effect.

## Available Tools

### 1. `write_fhir_resource`

Write (create or update) a FHIR resource to the server.

**Parameters:**
- `resource` (dict): A FHIR resource as a JSON object

**Behavior:**
1. Validates the resource using fhir-validator
2. Extracts `resourceType` to determine the endpoint
3. Creates (POST) if no `id` field, updates (PUT) if `id` exists
4. Returns validation errors for LLM to fix if invalid
5. Returns server errors for debugging

**Example:**
```python
await client.call_tool(
    name="write_fhir_resource",
    arguments={
        "resource": {
            "resourceType": "Patient",
            "name": [{"family": "Smith", "given": ["John"]}],
            "gender": "male"
        }
    }
)
```

### 2. `read_fhir_resource`

Read a specific FHIR resource by type and ID.

**Parameters:**
- `resource_type` (str): The FHIR resource type (e.g., "Patient", "Observation")
- `resource_id` (str): The ID of the resource

**Example:**
```python
await client.call_tool(
    name="read_fhir_resource",
    arguments={
        "resource_type": "Patient",
        "resource_id": "123"
    }
)
```

### 3. `search_fhir_resources`

Search for FHIR resources using query parameters.

**Parameters:**
- `resource_type` (str): The FHIR resource type to search
- `search_params` (dict, optional): Search parameters as key-value pairs

**Example:**
```python
await client.call_tool(
    name="search_fhir_resources",
    arguments={
        "resource_type": "Patient",
        "search_params": {
            "name": "Smith",
            "gender": "female"
        }
    }
)
```

### 4. `get_fhir_config`

Get the current FHIR server configuration settings.

**Example:**
```python
await client.call_tool(name="get_fhir_config")
```

## Security Features

### Read/Write Permissions

The server enforces read and write permissions through configuration:

- **Write-only mode** (`FHIR_ALLOW_READ=false`, `FHIR_ALLOW_WRITE=true`):
  - Write operations succeed but don't return resource data
  - Read and search tools return error messages
  - Useful for data ingestion pipelines

- **Read-only mode** (`FHIR_ALLOW_READ=true`, `FHIR_ALLOW_WRITE=false`):
  - Only read and search operations allowed
  - Write operations return error messages
  - Useful for data analysis and reporting

### Granular HTTP Method Control

For more precise control, use `FHIR_ALLOWED_METHODS` to specify exactly which HTTP methods are permitted. This configuration **takes precedence** over `FHIR_ALLOW_READ` and `FHIR_ALLOW_WRITE`.

**Examples:**

- **Read and create only** (`FHIR_ALLOWED_METHODS=GET,POST`):
  - Allows reading existing resources and creating new ones
  - Blocks updates (PUT) to existing resources
  - Useful for append-only data systems

- **Update only** (`FHIR_ALLOWED_METHODS=PUT`):
  - Allows updating existing resources only
  - Blocks reading and creating new resources
  - Useful for data correction workflows

- **Custom combinations**:
  - `GET,PUT` - Read and update, no creates
  - `POST` - Create only, no reads or updates
  - `GET,POST,PUT` - Full read/write access (equivalent to READ=true, WRITE=true)

### Validation

All resources are validated using the fhir-validator library before being sent to the server. This ensures:
- FHIR specification compliance
- Required fields are present
- Data types are correct
- References are valid

Invalid resources are rejected with detailed error messages for correction.

### Authentication

The server supports Bearer token authentication via the `FHIR_AUTH_TOKEN` environment variable. The token is included in all requests to the FHIR server.

## Error Handling

The server provides detailed error messages for common scenarios:

- **Validation errors**: Line-by-line validation issues with severity levels
- **404 errors**: Resource or endpoint not found
- **401/403 errors**: Authentication or authorization failures
- **400/422 errors**: Server-side validation or business rule violations
- **Network errors**: Connection issues or timeouts

All errors are returned to the calling LLM to enable automatic correction and retry.

## Development

### Project Structure

```
mcp-fhir/
├── server.py           # Main MCP server implementation
├── pyproject.toml      # Project dependencies
├── .env.example        # Example configuration
└── README.md           # This file
```

### Testing

The project includes comprehensive tests covering validation, permissions, error handling, and API interactions.

#### Running Tests

Using Make (recommended):
```bash
# Run all tests
make test

# Run tests with coverage report
make test-cov

# Run tests in watch mode (reruns on changes)
make test-watch
```

Using pytest directly:
```bash
# Install dev dependencies first
make install-dev

# Run tests
uv run pytest

# Run with coverage
uv run pytest --cov=. --cov-report=term-missing
```

#### Test Coverage

The test suite covers:
- ✅ FHIR resource validation before server submission
- ✅ Read/write permission enforcement (security)
- ✅ HTTP method routing (POST for create, PUT for update)
- ✅ Granular HTTP methods configuration (FHIR_ALLOWED_METHODS)
- ✅ Error handling and actionable LLM error messages
- ✅ Authentication token inclusion
- ✅ Server error responses (400, 401, 403, 404, 422)
- ✅ Configuration display

### Code Quality

```bash
# Run linter
make lint

# Format code
make format

# Check formatting without modifying
make check
```

### Available Make Commands

Run `make help` to see all available commands:

```
Setup Commands:
  make install        Install production dependencies
  make install-dev    Install development dependencies

Testing Commands:
  make test           Run all tests
  make test-cov       Run tests with coverage report
  make test-watch     Run tests in watch mode

Development Commands:
  make dev            Run server in development mode
  make run            Run server in production mode

Code Quality Commands:
  make lint           Run linter
  make format         Format code
  make check          Run lint and format check

Cleanup Commands:
  make clean          Remove cache and build artifacts
```

## License

[Add your license here]

## Contributing

[Add contribution guidelines here]
