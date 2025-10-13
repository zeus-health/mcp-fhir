# MCP FHIR Server

MCP server providing secure read/write access to FHIR APIs with built-in validation.

## Features

- **FHIR resource validation** using consolidated FHIR schemas
- **Create and update** resources (POST/PUT)
- **Read** resources by type and ID
- **Search** resources with query parameters
- **Granular permissions** via environment configuration
- **Bearer token authentication**
- **Detailed error messages** for debugging and LLM-based correction

## Installation

### Prerequisites

- Python 3.13+
- [uv](https://docs.astral.sh/uv/) (recommended) or pip

### Setup

```bash
# Clone the repository
git clone <repository-url>
cd mcp-fhir

# Install dependencies (production only)
uv sync

# For development (includes test tools, linter, etc.)
uv sync --extra dev

# Or with pip
pip install -e .
```

**Note:** The `make` commands will automatically install development dependencies when needed, so you can also just run `make test` directly after cloning.

## Configuration

Create a `.env` file:

```bash
cp .env.example .env
```

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `FHIR_BASE_URL` | `http://localhost:8080/fhir` | FHIR server base URL |
| `FHIR_ALLOW_READ` | `true` | Enable GET operations |
| `FHIR_ALLOW_WRITE` | `true` | Enable POST/PUT/PATCH/DELETE operations |
| `FHIR_AUTH_TOKEN` | _(empty)_ | Bearer token for authentication |
| `FHIR_ALLOWED_METHODS` | _(empty)_ | Comma-separated HTTP methods (overrides READ/WRITE) |

### Permission Model

**Option 1: Simple Read/Write** (default)
```bash
FHIR_ALLOW_READ=true   # Enables GET
FHIR_ALLOW_WRITE=true  # Enables POST, PUT, PATCH, DELETE
```

**Option 2: Granular Methods** (takes precedence)
```bash
FHIR_ALLOWED_METHODS=GET,POST  # Only read and create
```

Examples:
- `GET` - Read-only
- `POST,PUT` - Create and update only (no reads)
- `GET,POST` - Read and create (no updates)
- `GET,POST,PUT` - Full access

## Running

### Development
```bash
# Using make (recommended)
make dev

# Or directly
uv run fastmcp dev server.py
```

### Production
```bash
# Using make (recommended)
make run

# Or directly
uv run fastmcp run server.py
```

## Claude Desktop Integration

Edit your Claude Desktop config file:

**macOS**: `~/Library/Application Support/Claude/claude_desktop_config.json`
**Windows**: `%APPDATA%\Claude\claude_desktop_config.json`
**Linux**: `~/.config/Claude/claude_desktop_config.json`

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
        "FHIR_AUTH_TOKEN": "your-token-here"
      }
    }
  }
}
```

Restart Claude Desktop after editing.

## Tools

### `write_fhir_resource`

Create or update a FHIR resource.

**Parameters:**
- `resource` (object): FHIR resource JSON

**Behavior:**
1. Validates resource against FHIR schema
2. Uses POST if no `id` field (create), PUT if `id` exists (update)
3. Returns validation errors for correction if invalid
4. Returns server response on success (if `FHIR_ALLOW_READ=true`)

**Example resource:**
```json
{
  "resourceType": "Patient",
  "name": [{"family": "Smith", "given": ["John"]}],
  "gender": "male"
}
```

**Note:** If validation schema fails to load, validation is skipped (server-side validation still applies).

---

### `read_fhir_resource`

Read a resource by type and ID.

**Parameters:**
- `resource_type` (string): e.g., "Patient", "Observation"
- `resource_id` (string): Resource ID

**Returns:** JSON resource or error message

---

### `search_fhir_resources`

Search resources with query parameters.

**Parameters:**
- `resource_type` (string): Resource type to search
- `search_params` (object, optional): Query parameters

**Example search_params:**
```json
{
  "name": "Smith",
  "gender": "female"
}
```

**Returns:** FHIR Bundle with matching resources

---

### `get_fhir_config`

View current configuration.

**Returns:** Configuration summary including base URL, permissions, and allowed methods.

## Technical Details

### HTTP Headers

All requests include:
```
Content-Type: application/fhir+json
Accept: application/fhir+json
Authorization: Bearer {token}  (if FHIR_AUTH_TOKEN set)
```

### Timeouts

All requests timeout after 30 seconds.

### Error Handling

The server returns detailed errors for:

| Code | Description |
|------|-------------|
| 400 | Invalid request/validation error |
| 401 | Authentication failed |
| 403 | Insufficient permissions |
| 404 | Resource or endpoint not found |
| 422 | Business rule violation |
| Timeout | Connection timeout (30s) |

Errors include full server response when available for debugging.

### Validation

Resources are validated using the `fhir-validator` library before submission:
- Checks FHIR spec compliance
- Validates required fields and data types
- Verifies resource structure

If validation schema loading fails at startup, a warning is logged and validation is bypassed (server-side validation still occurs).

## Development

### Testing

```bash
# Run tests (automatically installs dev dependencies if needed)
make test

# With coverage
make test-cov

# Watch mode
make test-watch
```

Or directly:
```bash
uv run pytest
uv run pytest --cov=. --cov-report=term-missing
```

**Note:** All `make` commands automatically install development dependencies when needed, so new developers can simply run `make test` after cloning the repository.

### Code Quality

```bash
make lint    # Run linter (automatically installs dev dependencies)
make format  # Format code (automatically installs dev dependencies)
make check   # Lint + format check (automatically installs dev dependencies)
```

### Project Structure

```
mcp-fhir/
├── server.py          # MCP server implementation
├── fhir_validator.py  # FHIR validation logic
├── pyproject.toml     # Dependencies
├── .env.example       # Example configuration
└── tests/             # Test suite
```

## License

[Add license information]

## Contributing

[Add contribution guidelines]
