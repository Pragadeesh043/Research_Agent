# FastAPI Handbook

**From HTTP fundamentals to tested, database-backed Python APIs**

This handbook teaches the skills needed to design, build, test, and operate an API with FastAPI. The examples use Python 3.11+, Pydantic v2, and the SQLAlchemy 2.0 style. Basic Python functions, dictionaries, classes, and imports are enough to begin. The first lab walks through sending a real HTTP request. The capstone covers persistence, resource-level authorization, safe concurrent updates, and integration tests.

**How to read it.** Work through Chapters 1–6 before running the first lab. Chapters 7–13 explain the runtime and the major production features. Chapters 14–17 cover testing, contracts, deployment, and diagnosis. Build the capstone in Chapter 18, then use the exercises to check your understanding. All code and commands for the labs are included here.

**Verified environment.** The Python examples and lab tests were checked with Python 3.11.9, FastAPI 0.165.0, Starlette 1.10.0, Pydantic 2.14.4, SQLAlchemy 2.0.58, and Uvicorn 0.54.0. The quote and ticket apps were also run over a local HTTP connection. The Docker section provides a build recipe for a separate container environment.

## Contents

| Part | Chapters |
| --- | --- |
| I · Foundations | [1. FastAPI and the web stack](#1-fastapi-and-the-web-stack) · [2. HTTP semantics and API design](#2-http-semantics-and-api-design) · [3. Routing and request inputs](#3-routing-and-request-inputs) · [4. Pydantic validation and serialization](#4-pydantic-validation-and-serialization) · [5. Responses and error contracts](#5-responses-and-error-contracts) · [6. Lab: Build your first API](#6-lab-build-your-first-api) |
| II · Application architecture | [7. Dependencies, configuration, and lifespan](#7-dependencies-configuration-and-lifespan) · [8. Async, threads, and concurrency](#8-async-threads-and-concurrency) · [9. Databases, transactions, and migrations](#9-databases-transactions-and-migrations) · [10. Authentication and authorization](#10-authentication-and-authorization) · [11. Middleware, CORS, and request boundaries](#11-middleware-cors-and-request-boundaries) · [12. Files, streaming, and WebSockets](#12-files-streaming-and-websockets) · [13. Background jobs and external services](#13-background-jobs-and-external-services) |
| III · Engineering and operations | [14. Testing FastAPI applications](#14-testing-fastapi-applications) · [15. OpenAPI, compatibility, and versioning](#15-openapi-compatibility-and-versioning) · [16. Deployment, performance, and observability](#16-deployment-performance-and-observability) · [17. Troubleshooting by symptom](#17-troubleshooting-by-symptom) |
| IV · Practice and reference | [18. Capstone: Build a ticket API](#18-capstone-build-a-ticket-api) · [19. Exercises and answers](#19-exercises-and-answers) · [Glossary](#glossary) · [Production checklist](#production-checklist) · [Primary references](#primary-references) |

---

## 1. FastAPI and the web stack

**FastAPI** is a Python framework for building HTTP APIs and WebSocket endpoints. You map an HTTP method and path to a function, declare what it accepts and returns with type annotations, and compose reusable dependencies. FastAPI uses those declarations at request time for validation and at development time to generate an OpenAPI document. Starlette supplies much of the ASGI routing, transport, middleware, and response machinery. Pydantic implements data validation and serialization. An ASGI server such as Uvicorn accepts network connections and runs the application. [FastAPI first steps](https://fastapi.tiangolo.com/tutorial/first-steps/) · [ASGI specification](https://asgi.readthedocs.io/en/latest/specs/main.html)

| Component | Responsibility | Example |
| --- | --- | --- |
| Client | Builds requests and consumes responses | Browser, CLI, mobile app, or another backend |
| Reverse proxy or load balancer | Terminates TLS, routes traffic, and applies edge policy where configured | Sends traffic for `/api` to the application |
| ASGI server | Handles network protocols and exchanges application events | Uvicorn invokes the application for a request |
| Starlette and FastAPI | Route requests, run middleware, resolve dependencies, validate inputs, call handlers | `GET /tickets/42` selects a path operation |
| Pydantic | Validates inputs and serializes declared outputs | Rejects an invalid status or converts an ISO date |
| Application services | Apply business rules and authorization and interact with dependencies | Change a ticket's status only in the caller's team |
| Storage and queue | Persist records or durable work | Database commit, event outbox, or task queue |

### A request through the stack

```text
Client → ASGI server → application middleware → route match
                                            → parse request and resolve dependencies
                                            → validate path, query, headers, and body
                                            → call handler and application services
                                            → serialize result or handle error
       ← HTTP status, headers, and optional body ←
```

This is the successful path at a conceptual level. Parsing, dependency resolution, and validation can interleave. Middleware can finish a request early. Response streaming continues after the handler returns, which matters for cleanup, errors, and cancellation.

An **ASGI** application is an async callable receiving `scope`, `receive`, and `send`. The scope has metadata about an HTTP request, WebSocket connection, or lifespan cycle. `receive` and `send` exchange messages with the server. Framework users generally work with `Request`, `Response`, and declared parameters. Understanding the event boundary helps explain why a response might already have sent its headers when a later streaming operation fails. **WSGI** is an older callable interface for synchronous HTTP applications. ASGI supports long-lived, event-driven connections and WebSockets. [ASGI main specification](https://asgi.readthedocs.io/en/latest/specs/main.html) · [ASGI HTTP and WebSocket specification](https://asgi.readthedocs.io/en/latest/specs/www.html)

### What type hints buy you

Python annotations communicate expected shapes to type checkers, IDEs, and libraries. A function annotated with `age: int` can still be invoked directly with a string at runtime. When FastAPI handles a request, it inspects the declaration, finds the incoming value, and invokes validation. Calling a route function directly in a unit test skips that framework behavior. This is one reason to test both business functions and the API through HTTP.

```python
def is_adult(age: int) -> bool:
    return age >= 18
```

The return annotation describes the result. It neither changes the comparison nor protects callers of an ordinary function. Later, a Pydantic input model will make validation explicit at the application boundary.

### Where FastAPI fits

FastAPI works well for typed service interfaces, API backends, ML inference endpoints, and integration services. A backend often also needs a database, migrations, identity provider, queue, scheduler, and monitoring. Those are independent architectural choices. Use the same decision method throughout this guide. Identify the API contract, decide who is allowed to perform the operation, define failure behavior, and verify it through the normal request path.

---

## 2. HTTP semantics and API design

### Read a request and a response

These are illustrative HTTP/1.1 messages. Many clients display a structured view, and protocols such as HTTP/2 use different framing with the same core semantics.

```http
GET /tickets?status=open&limit=20 HTTP/1.1
Host: api.example.test
Accept: application/json
```

```http
HTTP/1.1 200 OK
Content-Type: application/json
Cache-Control: private

{"items":[{"id":42,"title":"Reset workstation","status":"open"}]}
```

The **method** states what the client wants to do. The **path** identifies the target resource or collection. The **query** conveys filters or other modifiers. **Headers** carry metadata such as an authorization credential, accepted format, correlation ID, or conditional update. Some messages carry a **body** such as JSON, a file, or a stream. `Content-Type` describes the representation sent. `Accept` describes which representations the client can use. A representation may be encoded or compressed as indicated by other headers.

**Example design.** Use `GET /tickets/42` to read one resource, `GET /tickets?status=open` to browse a filtered collection, `POST /tickets` to create, and `PATCH /tickets/42` to change selected fields. The URI identifies the resource and the method expresses the operation. Explicit actions such as `POST /tickets/42/reopen` can be appropriate when a named transition has its own request and effect. Document its preconditions and retry behavior.

### Methods and repeated requests

| Method | Common intent | Safe? | Idempotent by HTTP semantics? |
| --- | --- | --- | --- |
| `GET` | Read a representation | Yes | Yes |
| `HEAD` | Obtain metadata corresponding to a GET, without content | Yes | Yes |
| `OPTIONS` | Discover communication options, including browser preflight usage | Yes | Yes |
| `POST` | Process submitted input or create a resource | No | No general guarantee |
| `PUT` | Replace the representation at the target URI, or create it there when supported | No | Yes |
| `PATCH` | Apply a partial modification according to the patch format and contract | No | Depends on the defined operation |
| `DELETE` | Remove the target resource association or initiate documented deletion | No | Yes |

A **safe** method is intended for reads. Logging or statistics can still change as side effects. An **idempotent** method has the same intended effect when repeated. A DELETE can return 204 the first time and 404 later while leaving the same intended final state. “Set priority to 3” can be idempotent under a PATCH contract. “Increase priority by 1” generally is not. A POST can support safe retries through a durable idempotency key scoped to the caller and operation. A timeout leaves the client uncertain whether a write committed. [HTTP Semantics, RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html) · [PATCH Method, RFC 5789](https://www.rfc-editor.org/rfc/rfc5789.html)

**Practical design.** Put no required JSON body on a GET. Intermediaries or clients may reject or fail to forward it, and GET request content has no generally defined semantics. Use query parameters for simple filters. A complex search can have a documented POST request when necessary. Define whether query filters repeat as `status=open&status=closed` or use another explicit encoding.

### Status codes give clients an action

| Status | Use it when | Typical client behavior |
| --- | --- | --- |
| `200 OK` | The operation succeeded and returns a representation | Consume the result |
| `201 Created` | The request created a resource | Use the response and `Location` when appropriate |
| `202 Accepted` | The request was accepted for later processing | Check a status resource or wait for an event |
| `204 No Content` | The operation succeeded with no response content | Treat success as complete. Skip JSON parsing. |
| `304 Not Modified` | A conditional read can reuse its cached representation | Reuse cached content |
| `400 Bad Request` | The request fails a protocol, parsing, or endpoint-specific requirement | Correct the request |
| `401 Unauthorized` | Valid authentication credentials are missing or rejected | Authenticate or refresh credentials |
| `403 Forbidden` | The actor lacks permission for the operation | Request access or choose a permitted action |
| `404 Not Found` | The resource is unavailable under the route's visibility policy | Check its ID, existence, or scope |
| `405 Method Not Allowed` | The path exists for other methods | Consult `Allow` and the contract |
| `409 Conflict` | Current resource state conflicts with the operation | Resolve a uniqueness or state conflict |
| `412 Precondition Failed` | A condition such as `If-Match` no longer holds | Fetch the current version and decide whether to retry |
| `413 Content Too Large` | Input exceeds a configured request limit | Send a smaller payload |
| `415 Unsupported Media Type` | The endpoint cannot process the sent media type | Choose a supported type |
| `422 Unprocessable Content` | The supplied input fails semantic validation. FastAPI also uses 422 for many request-validation failures. | Correct fields or their encoding using error details |
| `428 Precondition Required` | The endpoint requires a condition such as `If-Match` | Include the required precondition |
| `429 Too Many Requests` | A rate or quota limit is exceeded | Back off according to the policy and `Retry-After` if present |
| `500 / 502 / 503 / 504` | An internal, gateway, availability, or timeout failure occurred | Follow the endpoint's retry and escalation policy |

A `401` response typically includes the relevant `WWW-Authenticate` challenge. A `204` response has no body. A client should generally examine the status and the declared media type before parsing. [HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110.html) · [Additional HTTP Status Codes, RFC 6585](https://www.rfc-editor.org/rfc/rfc6585.html)

### Pagination and conditional requests

**Offset pagination** uses `offset` and `limit`. It is straightforward and useful for small bounded lists. Concurrent inserts or deletions can shift later pages, and large offsets can be costly. **Cursor pagination** uses a stable ordering and a cursor carrying the last seen sort tuple. For order `(created_at DESC, id DESC)`, a cursor can hold both fields to handle ties. Define whether a cursor refers to a moving view or snapshot, preserve filters across pages, and cap the page size. Use an opaque token signed or validated as appropriate. The authorization predicate must apply to every page.

**ETag** is a validator for a representation. A cache can send `If-None-Match` to check freshness. A writer can send `If-Match` to request an update only if the current representation still matches. For a record with strong ETag `"7"`, a successful update may advance the tag to `"8"`. A second writer with `"7"` receives 412 when no other required checks fail. The database must enforce the condition atomically with the update. A prior read followed by an unconditional write leaves a race. [HTTP conditional requests](https://www.rfc-editor.org/rfc/rfc9110.html#name-conditional-requests) · [HTTP Caching, RFC 9111](https://www.rfc-editor.org/rfc/rfc9111.html)

---

## 3. Routing and request inputs

A **path operation** is FastAPI's name for handling one HTTP method on one path. A decorator registers the function. FastAPI distinguishes different inputs from their names, types, and explicit declaration markers.

| Source | Example declaration | Request example |
| --- | --- | --- |
| Path | `ticket_id: Annotated[int, Path(ge=1)]` | `/tickets/42` |
| Query | `limit: Annotated[int, Query(ge=1, le=100)] = 20` | `?limit=10` |
| Header | `request_id: Annotated[str \| None, Header()] = None` | `Request-Id: abc` |
| Cookie | `session: Annotated[str \| None, Cookie()] = None` | `Cookie: session=...` |
| JSON body | `payload: TicketCreate` where `TicketCreate` is a Pydantic model | `{"title":"New ticket"}` |
| Explicit JSON scalar | `rating: Annotated[int, Body(ge=1, le=5)]` | `4` |
| Form field | `label: Annotated[str, Form()]` | Form-encoded data or multipart |
| File | `attachment: UploadFile` | Multipart form |
| Request object | `request: Request` | Access to lower-level ASGI-backed request data |

The table shows conceptual patterns. Import `Annotated` from `typing` and the request markers from `fastapi`. FastAPI typically treats an undeclared singular value as a query parameter unless it corresponds to a path placeholder. A Pydantic model is usually inferred as a request body. Explicit markers clarify the intended contract and can add metadata, aliases, and constraints. [Path parameters](https://fastapi.tiangolo.com/tutorial/path-params/) · [Query validation](https://fastapi.tiangolo.com/tutorial/query-params-str-validations/) · [Request body](https://fastapi.tiangolo.com/tutorial/body/)

### Required, optional, and nullable

```python
from typing import Annotated

from fastapi import FastAPI, Header, Path, Query

app = FastAPI()


@app.get("/tickets/recent")
def recent_tickets():
    return {"items": []}


@app.get("/tickets/{ticket_id}")
def get_ticket(
    ticket_id: Annotated[int, Path(ge=1)],
    include: Annotated[list[str] | None, Query()] = None,
    request_id: Annotated[str | None, Header(alias="X-Request-ID")] = None,
):
    return {"id": ticket_id, "include": include or [], "request_id": request_id}
```

A path parameter is part of the route and required. `include` has a default of `None`, so the query may omit it. For `?include=history&include=comments` the route gets a list. A query value is text on the wire. The string `"null"` and an omitted query parameter are different inputs. In JSON a literal `null` is a value. For a Pydantic model, `field: str | None` accepts a string or null but requires the field to appear. Add `= None` to allow omission as well.

**Routing order.** Register `/tickets/recent` before a generic `/tickets/{ticket_id}` route. An HTTP request can match the broader path before validation identifies that “recent” is not an integer. Use path design that makes the paths distinct, or add a router convertor to constrain what matches when appropriate. Matching and validation happen at different stages. [Starlette routing](https://www.starlette.dev/routing/) · [FastAPI path order](https://fastapi.tiangolo.com/tutorial/path-params/#order-matters)

### Bodies and representation shape

A single Pydantic body parameter normally consumes the JSON object directly. `Body(embed=True)` wraps that parameter in an outer field. Multiple body parameters also change the expected shape. Treat that change as part of the API contract and inspect `/openapi.json`. HTTP requests have one body representation. Combine `File` and `Form` in multipart when uploading with metadata. For a structured JSON subdocument in multipart, define how a text part is decoded and validated or create a separate JSON metadata endpoint. [Multiple body parameters](https://fastapi.tiangolo.com/tutorial/body-multiple-params/) · [Forms and files](https://fastapi.tiangolo.com/tutorial/request-forms-and-files/)

**Key practice.** Use typed IDs, bounded pagination, repeated list filters when appropriate, and explicit aliases for protocol header names. Reject unsupported or ambiguous combinations in one place. Validate values again at the business or storage layer where the same service has non-HTTP callers.

---

## 4. Pydantic validation and serialization

A **schema** describes the data a boundary accepts or emits. A Pydantic model uses Python types and validators to turn incoming data into a typed object. FastAPI turns those schemas into OpenAPI request and response definitions. The API shape, internal domain object, and database row can evolve at different speeds. Define models at a boundary when that keeps public fields, defaults, and rules clear. [Pydantic models](https://docs.pydantic.dev/latest/concepts/models/)

### Input, patch, and output models

```python
from datetime import datetime
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class TicketStatus(str, Enum):
    open = "open"
    closed = "closed"


class TicketCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title
    tags: list[str] = Field(default_factory=list)


class TicketPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title | None = None
    status: TicketStatus | None = None


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: Title
    status: TicketStatus
    created_at: datetime
```

- `Field` and `StringConstraints` put constraints on data and often publish corresponding JSON Schema constraints. Add lists' inner-element constraints as well as list length where required.
- `extra="forbid"` rejects unknown inputs. This catches typos such as `titel`. Consider compatibility needs before enforcing the same choice for all consumers or event payloads.
- `default_factory` expresses generation of a fresh value for each model instance.
- `from_attributes=True` tells Pydantic to read fields from object attributes during validation, useful for ORM output. It can trigger lazy access. Load the fields needed for serialization while the storage context is valid.
- By default Pydantic uses coercion for some compatible representations. A JSON string `"6"` may become an integer in lax mode. Use strict fields for distinctions that matter, and test JSON, path, query, and Python input separately. Strict behavior can differ between JSON and Python validation for types that lack a native JSON representation.

### Pydantic v2 tools

| Operation | Pydantic v2 API | Purpose |
| --- | --- | --- |
| Validate an object | `MyModel.model_validate(value)` | Construct a model from Python data or configured attributes |
| Validate JSON | `MyModel.model_validate_json(raw)` | Parse and validate JSON bytes or text |
| Dump standard Python data | `model.model_dump()` | Return a Python dictionary that can still contain dates or other native objects |
| Dump JSON-compatible data | `model.model_dump(mode="json")` | Return structured values suitable for encoding as JSON |
| Encode JSON text | `model.model_dump_json()` | Return serialized JSON text |
| Validate an inline type | `TypeAdapter(list[MyModel]).validate_python(value)` | Validate a type without declaring a wrapper model |
| Inspect declared schema | `MyModel.model_json_schema()` | Generate the model's JSON Schema |
| Derive changed fields | `model.model_dump(exclude_unset=True)` | Include fields supplied by the client even if their value is null |

Older Pydantic v1 examples often use `dict()`, `parse_obj()`, `orm_mode`, and `@validator`. When working in a v2 project, follow the corresponding v2 APIs and the migration guide. `model_copy(update=...)` assumes the updates are trusted and does not revalidate them. If a merged object needs cross-field validation, build merged input data and call `model_validate` on it. [Pydantic v2 migration guide](https://docs.pydantic.dev/latest/migration/) · [Pydantic serialization](https://docs.pydantic.dev/latest/concepts/serialization/)

### Validation is a layered job

**Shape validation** checks the syntactic contract. `quantity` may be an integer $\ge 1$. **Cross-field validation** checks combinations such as “start date is no later than end date”. `@field_validator` can normalize or validate one field. `@model_validator(mode="after")` can check the constructed model's fields together. **Business validation** asks whether the operation makes sense given actor and current state. **Storage constraints** protect invariants across concurrent requests and direct writers. A title's maximum length belongs at the input boundary. A uniqueness condition needs a database constraint even if a service checks it first.

### PATCH and field absence

Given `{"title": "Updated"}`, `exclude_unset=True` returns only `title`. Given `{"title": null}`, it includes `title=None`. Decide whether that clears the field or is invalid. `exclude_none=True` would lose the distinction. On a patch endpoint, examples and tests should cover omitted fields, explicit null, invalid enum values, unknown properties, and attempted identity or ownership changes. Keep writable fields explicit. A database row can expose internal version, tenant, role, or approval fields that ordinary callers should never set. [FastAPI partial updates](https://fastapi.tiangolo.com/tutorial/body-updates/)

---


## 5. Responses and error contracts

A handler normally returns a Python object. FastAPI can validate, filter, and serialize it using the declared response model. If the handler returns a raw `Response` subclass, it controls the body and headers directly and bypasses normal response-model validation and filtering. Use a concrete response when streaming, sending a file, or intentionally returning a body with a different media type. Document those outcomes with the decorator and test the actual wire response. [Response models](https://fastapi.tiangolo.com/tutorial/response-model/) · [Custom responses](https://fastapi.tiangolo.com/advanced/custom-response/)

| Return path | Example | Behavior |
| --- | --- | --- |
| Ordinary object with a response model | `return ticket` with `response_model=TicketOut` | Public shape is validated and documented |
| Injected response metadata | Set `response.headers["ETag"] = '"7"'`, then return a model | Metadata changes while model serialization still happens |
| Direct response | `return Response(status_code=204)` | Handler supplies status and body directly |
| Direct JSON response | `return JSONResponse(status_code=409, content=problem)` | Handler supplies already JSON-compatible data |
| Error exception | `raise HTTPException(status_code=404, detail="Ticket not found")` | Framework generates its error response |
| Internal response failure | Handler returns data incompatible with declared output | Treat as a server-side bug and inspect the exception |

Do not return `model_dump_json()` to an endpoint that expects a model or ordinary JSON data. It is already encoded text and may be treated as a JSON string or fail the response schema. Use `model_dump(mode="json")` when a response class needs JSON-compatible objects. Explicitly return `Response(status_code=204)` when providing no content. [Response headers](https://fastapi.tiangolo.com/advanced/response-headers/) · [Handling errors](https://fastapi.tiangolo.com/tutorial/handling-errors/)

### Public error shape

Clients need a stable machine-readable error code or type, a suitable HTTP status, and enough safe detail to decide what to do. A consistent contract reduces fragile parsing of prose. RFC 9457 defines `application/problem+json` with standard fields `type`, `title`, `status`, `detail`, and `instance`. You can add documented fields such as `errors` for validation issues and `request_id` for support. Keep sensitive identifiers and raw invalid input out of public errors. [Problem Details for HTTP APIs, RFC 9457](https://www.rfc-editor.org/rfc/rfc9457.html)

```json
{
  "type": "https://api.example.test/problems/state-conflict",
  "title": "State conflict",
  "status": 409,
  "detail": "A closed ticket cannot be reassigned.",
  "request_id": "req_7cd6f0"
}
```

FastAPI's default HTTP exception takes `detail`, which can contain JSON values. Request-validation failures are represented by `RequestValidationError`. Some default validation payloads include the invalid input and context, so review error handling for credential or sensitive forms. For a unified error contract, register handlers for relevant framework exceptions and for typed domain exceptions. A custom HTTP-exception handler should preserve required protocol headers such as `WWW-Authenticate`; otherwise a correct status may lose authentication semantics. A generic 500 response should avoid implementation or database details; capture a controlled internal trace instead.

**Failure mapping example.** Constructing an invalid body produces a validation response. Authenticating with a bad key produces 401. Asking for a resource outside visible scope can return 404 by policy. Losing an optimistic concurrency race produces 412. An unexpected database exception produces an internal error, and may deserve 503 if a known service dependency is unavailable and the API defines that mapping. Only map expected failure classes to a specific client response.

---

## 6. Lab: Build your first API

This API calculates an order quote using integers for money, a bounded quantity, and a simple illustrative tax rate. It also exposes a typed path and query example. The calculation is stateless, so requests can be handled independently.

### Create an environment

Create a directory such as `fastapi-lab` and enter it. The commands below install a compatible family into an isolated environment. Freeze a tested resolution for a project that will be shared or deployed.

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install "fastapi>=0.121,<1" "uvicorn>=0.35,<1" "pydantic>=2.11,<3"
```

**Linux or macOS**

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install 'fastapi>=0.121,<1' 'uvicorn>=0.35,<1' 'pydantic>=2.11,<3'
```

### Write the application

Save this block as `main.py`. The file name and object name determine the Uvicorn import string `main:app`.

```python
from typing import Annotated, Literal

from fastapi import FastAPI, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field

app = FastAPI(title="Quote API", version="1.0.0")


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: Annotated[int, Field(strict=True, ge=1, le=1_000)]
    unit_price_cents: Annotated[int, Field(strict=True, ge=0, le=1_000_000)]
    tax_bps: Annotated[int, Field(strict=True, ge=0, le=10_000)] = 0


class QuoteOut(BaseModel):
    currency: Literal["USD"] = "USD"
    subtotal_cents: int
    tax_cents: int
    total_cents: int


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/items/{item_id}")
def item(
    item_id: Annotated[int, Path(ge=1)],
    include_details: Annotated[bool, Query()] = False,
):
    return {"id": item_id, "include_details": include_details}


@app.post("/quotes", response_model=QuoteOut, status_code=status.HTTP_200_OK)
def quote(payload: QuoteRequest) -> QuoteOut:
    subtotal = payload.quantity * payload.unit_price_cents
    # Round a nonnegative fraction of a cent half up.
    tax = (subtotal * payload.tax_bps + 5_000) // 10_000
    return QuoteOut(subtotal_cents=subtotal, tax_cents=tax, total_cents=subtotal + tax)
```

Use `.\.venv\Scripts\python.exe -m uvicorn main:app --reload` on Windows or `./.venv/bin/python -m uvicorn main:app --reload` on Linux or macOS. Start Uvicorn from the directory containing `main.py`. The default local URL is `http://127.0.0.1:8000`. Reload is convenient while editing and intended for local development. [Uvicorn settings](https://www.uvicorn.org/settings/)

### Exercise the endpoints

Open `http://127.0.0.1:8000/docs` for the interactive Swagger UI, `/redoc` for the alternate documentation interface when enabled, or `/openapi.json` for the schema. For a terminal request, use the following in a second terminal while the server is running.

**PowerShell**

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/items/42?include_details=true'
$quote = @{ quantity = 3; unit_price_cents = 199; tax_bps = 500 } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/quotes' -ContentType 'application/json' -Body $quote
```

**Bash**

```bash
curl -i 'http://127.0.0.1:8000/items/42?include_details=true'
curl -i -X POST 'http://127.0.0.1:8000/quotes' \
  -H 'Content-Type: application/json' \
  -d '{"quantity":3,"unit_price_cents":199,"tax_bps":500}'
```

```json
{"currency":"USD","subtotal_cents":597,"tax_cents":30,"total_cents":627}
```

Five hundred basis points represent 5%. The example's tax is 29.85 cents before rounding. A stateless calculation returns 200 because this handler creates no stored resource. Change `quantity` to `0` or to a JSON string `"3"`. Both should return 422 under the strict field declaration. Try `GET /items/0` to observe a path-validation error. Delete the `tax_bps` field to exercise the default.

Use the OpenAPI document to find where paths, parameters, request bodies, responses, and schemas are declared. Make a temporary change to the maximum quantity, rerun, and check that the request behavior and documented schema agree. Then add a single assertion for the expected total using Chapter 14's TestClient example.

---

## 7. Dependencies, configuration, and lifespan

A **dependency** is a function or other callable FastAPI invokes to obtain a value or enforce a requirement before a path operation completes. It can have its own inputs and dependencies, forming a graph. Useful examples include authenticated principals, settings, request-scoped database sessions, pagination, and permissions. An explicit type alias keeps related handlers readable.

```python
from typing import Annotated

from fastapi import Depends, FastAPI, Query

app = FastAPI()


def get_page(
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> tuple[int, int]:
    return limit, offset


Page = Annotated[tuple[int, int], Depends(get_page)]


@app.get("/reports")
def reports(page: Page):
    limit, offset = page
    return {"limit": limit, "offset": offset, "items": []}
```

FastAPI normally reuses the same dependency result within a request when called in a compatible dependency graph. This supports one session used by several parts of a handler. `use_cache=False` can require a fresh evaluation for an individual declaration. `Depends` takes the callable, such as `Depends(get_page)`. Calling it in the declaration would execute ordinary Python at import time. Dependencies can be async or sync. Put reusable application logic in ordinary functions or services, so CLI commands and tests can call the same logic without a request object. [FastAPI dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/)

### Cleanup with yield

A generator dependency can acquire a resource, `yield` it to the handler, and release it in `finally` or a context manager. The pattern is useful for sessions and other scoped handles.

```python
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


Db = Annotated[Session, Depends(get_session)]
```

For current FastAPI versions covered here, a yield dependency normally has request scope and cleanup after the response is sent. `Depends(get_session, scope="function")` cleans up before the response is sent, after the path operation finishes. These choices matter when a response stream uses a resource. Return concrete output or use a resource inside the stream's own lifetime as appropriate. Commit writes in the handler or service before reporting success. A commit during a post-response cleanup can fail too late to change a 2xx response. Exceptions re-raised from cleanup or dependencies can affect the result according to timing and middleware. [Dependencies with yield](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/) · [Advanced dependencies](https://fastapi.tiangolo.com/advanced/advanced-dependencies/)

### Application lifespan

Use an async context manager for setup and teardown associated with one application process. Initialize resources such as a shared HTTP client, engine, telemetry exporter, or loaded model at startup. Close them on shutdown. Per-request work can acquire a pooled connection or session from those resources. With multiple workers, each worker has its own resources and in-memory state.

```python
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI


@asynccontextmanager
async def lifespan(app: FastAPI):
    timeout = httpx.Timeout(5.0, connect=2.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        app.state.http_client = client
        yield


app = FastAPI(lifespan=lifespan)
```

Use `with TestClient(app)` in synchronous integration tests that depend on startup state. Tests that call `httpx.ASGITransport` directly need explicit lifespan management. Prefer lifespan for new apps over legacy startup and shutdown decorators. If introducing a lifespan handler into an older app, migrate the old event behavior into the new lifecycle. [FastAPI lifespan events](https://fastapi.tiangolo.com/advanced/events/) · [HTTPX ASGI transport](https://www.python-httpx.org/advanced/transports/#asgi-transport)

### Settings and project structure

Use `pydantic-settings` to validate environment variables into typed settings when the process starts. Use an application-specific prefix. Avoid a mix of hidden defaults, multiple competing configuration sources, and import-time network calls. For real deployment, supply secrets through the environment or a secret manager. `SecretStr` masks common string representations, but explicit access can reveal the value. Avoid passing secrets into log fields and exception messages. Prefer an app factory such as `create_app(settings)` when it helps create independently configured app instances for tests.

```text
app/
  main.py          Assemble the application, lifespan, and routers
  config.py        Typed settings and environment configuration
  api/
    tickets.py     Path operations and response contracts
    dependencies.py  Request-scoped identity, sessions, and pagination
  domain/
    tickets.py     Business rules and domain errors
  persistence/
    models.py      Database models
    repository.py  Queries and storage operations
tests/
  test_tickets.py  API integration and authorization tests
migrations/        Reviewed, versioned schema changes
```

This layout is an example. A small service may fit in a few files. Use `APIRouter` to compose path operations with shared prefixes, tags, and dependencies. Use `include_router` when routes form one API and schema. A mounted ASGI subapplication has its own application behavior and often its own docs; manage its lifecycle explicitly. [Bigger applications](https://fastapi.tiangolo.com/tutorial/bigger-applications/) · [Pydantic Settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)

---

## 8. Async, threads, and concurrency

**Concurrency** means work can make progress while other work is waiting. **Parallelism** means work runs simultaneously. An event loop runs asynchronous tasks cooperatively. At an actual suspension point such as waiting for a socket, the loop can run other tasks. The event loop still cannot advance other tasks while one coroutine runs long CPU work or blocks on synchronous I/O.

| Work in the handler | Common choice | Reason |
| --- | --- | --- |
| Async network calls with `httpx.AsyncClient` or an async database driver | `async def` and `await` | The event loop can schedule other tasks during I/O |
| Synchronous SQLAlchemy session and blocking driver | `def` handler and sync dependencies | Framework offloads sync handlers and dependencies through a worker thread pathway |
| Async handler with one legacy blocking I/O function | Explicit thread offload at that boundary | Keep the loop responsive and bound thread use |
| Sustained CPU work | Process pool, job worker, or specialized compute service | Separate CPU-heavy work from the request loop |
| Small pure-Python transformation | Inline in either style | Work is short and predictable |

Starlette uses AnyIO for thread offloading. Its default thread capacity is shared by activities that use that limiter, including sync endpoints, sync dependencies, and operations such as some file and background tasks. Confirm limits in your runtime. More threads consume memory and can overload a database or external service. A sync helper called directly inside an `async def` handler runs in the caller's thread unless explicitly offloaded. Declaring the helper with `def` alone does not move it. [FastAPI concurrency](https://fastapi.tiangolo.com/async/) · [Starlette thread pool](https://www.starlette.dev/threadpool/)

### Understand the scheduling failure

```python
import asyncio


async def cooperative_pause() -> None:
    # time.sleep(1) here would block the event loop.
    await asyncio.sleep(1)
```

Although both calls can take about one second, the awaited version suspends this task and permits other work. The same distinction applies to synchronous `requests.get(...)` versus awaiting an async HTTP client. Prefer a coherent execution model through the handler and its dependencies. The capstone uses ordinary `def` with a sync database driver.

### Parallel calls need a budget

Two independent upstream calls that each take 150 ms can often finish in around 150 ms plus overhead when launched concurrently. If the second depends on the first, their latencies add. With Python 3.11, `asyncio.TaskGroup` offers structured concurrency, including sibling cancellation on a child failure. Add connect/read/overall timeouts as appropriate and cap fan-out with a limiter or semaphore. Use one session per independent SQLAlchemy task when using `AsyncSession`. A mutable session tracks transaction state and cannot safely serve concurrent tasks.

**Capacity example.** If 80 requests/s each hold one database connection for 100 ms on average, steady-state connection demand is roughly $80(0.100)=8$ on average. Bursts and slow queries can raise the peak. A process pool of 10 connections with overflow 5 allows up to 15 simultaneous connections for that process. Four replicas with two processes each can attempt up to $4\times2\times15=120$ connections before other clients. Pool choice depends on database capacity and the measured holding time. [SQLAlchemy session concurrency](https://docs.sqlalchemy.org/en/20/orm/session_basics.html#is-the-session-thread-safe-is-asyncsession-safe-to-share-in-concurrent-tasks)

### Timeouts, cancellation, and shared state

Set timeouts with a parent request budget in mind. A connect timeout covers a different phase from a read timeout, and an inactivity timeout may reset on progress. For a long stream or multi-call workflow, consider an overall wall-clock deadline. An application should treat cancellation as control flow and release resources in context managers or `finally` blocks. Cancelling a wait for a thread generally cannot undo work that thread already started. A client disconnect also does not automatically roll back an operation that already committed. Use idempotency, transactions, and cleanup so retry and disconnect behavior is predictable.

Module globals exist per process. Dicts, locks, counters, and in-process caches won't coordinate replicas. Shared read-mostly configuration or caches can be useful within a process. Business coordination belongs in a system designed for it, such as database uniqueness guarantees, an atomic shared store, or a durable scheduler.

---


## 9. Databases, transactions, and migrations

FastAPI works with synchronous and asynchronous database libraries. The framework handles HTTP and lifecycle. The database and application enforce persistence and invariants. The capstone uses SQLAlchemy 2.0 and file-backed SQLite to keep setup local. The principles carry over to relational systems such as PostgreSQL, with different concurrency, locking, types, and deployment details. [SQLAlchemy 2.0 ORM quick start](https://docs.sqlalchemy.org/en/20/orm/quickstart.html)

### Engine, connection, session, transaction

| Concept | Lifetime and purpose |
| --- | --- |
| **Engine** | A process-level SQLAlchemy object holding dialect and connection-pool configuration |
| **Connection** | Access to one database connection. Usually checked out of a pool for the needed duration. |
| **Session** | A unit-of-work object that tracks ORM objects and deals with database transactions and flushes |
| **Transaction** | A group of statements whose committed effects are made visible according to the database's guarantees |
| **Migration** | A versioned change to schema, data, or both, applied through a controlled deployment process |

Create an engine once per process under a compatible server lifecycle. Allocate a session for the request or transaction. Close it even on failure. The session is stateful. Share a session within one coherent unit of work, and give each independently concurrent operation its own session unless a carefully managed lower-level approach applies. Using a sync session in a `def` handler is a sound default. An async path needs an async engine, async driver, `AsyncSession`, and awaited operations. The underlying database and schema determine response time as much as Python concurrency. [Session basics](https://docs.sqlalchemy.org/en/20/orm/session_basics.html) · [SQLAlchemy asyncio](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html)

### Flush, commit, rollback, refresh

- **Flush** issues pending SQL to the database within the current transaction. It can assign generated IDs and reveal integrity errors. Other transactions usually cannot see uncommitted changes.
- **Commit** finalizes an active transaction. Complete it before confirming the write to the client. A response can still be lost after commit, so clients may retry.
- **Rollback** discards uncommitted work and brings a failed session back to an appropriate state. Context-managed transaction blocks can do this automatically when an exception escapes.
- **Refresh** reloads attributes for an object. Use deliberate loading or return snapshots when an output depends on generated defaults and the session will close.

```python
from sqlalchemy.exc import IntegrityError


def create_ticket(session, ticket):
    try:
        session.add(ticket)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise
    session.refresh(ticket)
    return ticket
```

This service assumes ownership of the commit for that unit of work. An alternative is a caller-owned transaction block that orchestrates several operations. Keep commit ownership explicit so helpers don't commit unrelated work in the same session. When handling a uniqueness violation, map only the expected constraint to a 409. The same exception class can represent a foreign-key or check-constraint bug, so avoid a blanket “already exists” response for every `IntegrityError`.

### Scope and concurrency belong in the query

Use bound parameters or ORM expressions for values. Let the client choose from an explicit allowlist of sort modes and fields. Authorize resource access with the tenant/team predicate in a query that fetches or modifies the row. A row's database ID is often guessable; always derive tenant scope from verified identity.

```sql
UPDATE tickets
SET title = :title, version = version + 1
WHERE id = :ticket_id
  AND team_id = :authenticated_team_id
  AND version = :expected_version;
```

A zero-row result can mean the ticket is absent, outside the caller's scope, or changed. If distinguishing 404 from 412 is useful, check existence with the same authorization predicate, under the intended transaction and isolation behavior. A one-row update demonstrates that the version and authorization held at the moment of write. Database uniqueness constraints give the same kind of race protection for “one record per key”. Isolation levels, locks, and availability of `RETURNING` vary. Target the actual production database in integration tests for these behaviors.

**Worked race.** Two clients read version 7. A commits an update matching version 7 and increments it to 8. B's update also expects 7, so its predicate no longer matches. The service returns 412. B can fetch version 8 and decide how to merge or reapply its intent. An unconditional update after a version check in a separate statement could lose A's change.

### Query shape and performance

- Select and order with a stable sort. Fetch requested pages without loading an entire table in Python. Put bounds on limits and return only necessary columns.
- Design indexes for common scope, filter, and sort patterns. For `WHERE team_id = ? ORDER BY created_at DESC, id DESC`, a composite index beginning with `team_id` and then the ordering columns is worth testing with an actual query plan.
- An **N+1** pattern is one query for a list and another for each row's relationship. SQLAlchemy's `selectinload` or a different query shape can fetch related data in bounded queries. Joined loading can multiply result rows. Measure with SQL traces and realistic cardinality.
- Be deliberate about lazy loading. An ORM object can need an open session to load missing relationships, and async ORM code needs explicit strategies for attributes requiring I/O. Serialize known fields deliberately.
- Release connections before long waits on remote services, expensive serialization, or streaming when possible. A short query can still drive pool pressure if the request holds its connection afterward.

### Schema changes and migration safety

Alembic tracks applied revisions and runs migration scripts. `alembic revision --autogenerate -m "add ticket priority"` proposes changes after comparison with configured model metadata. Review the script before applying. Autogenerate has limits, including how it recognizes renames and custom types. Run `alembic upgrade head` as an explicit process after verifying the target database and staging behavior. Keep schema management separate from autoscaled workers. The capstone's `create_all()` is a local bootstrap for a fresh SQLite database. It creates missing tables but does not do general schema evolution. [Alembic tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html) · [Alembic autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html)

For rolling changes, use **expand and contract**. Add compatible schema first. Ship application code that works during transition. Backfill in safe bounded batches and verify. Enforce the new constraint and remove old columns only after the old code is gone and rollback expectations are understood. Test migration duration, locks, data correctness, restore behavior, and the ability to pause or recover from a partially finished backfill.

---

## 10. Authentication and authorization

**Authentication** establishes who or what is calling. **Authorization** determines which operation that principal may perform on a particular resource. **Identity** may come from a browser login, a machine credential, or a trusted service boundary. Verify it before deriving roles, scopes, user ID, or tenant ID. Authorize every resource operation with trusted identity and current data. [FastAPI security](https://fastapi.tiangolo.com/tutorial/security/) · [OWASP Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)

### Choose the credential and protocol

| Mechanism | Typical fit | What you must implement or rely on |
| --- | --- | --- |
| **API key** | Known integration or service client | High entropy, credential storage policy, ownership, scopes, rotation, revocation, and TLS |
| **Opaque bearer token** | Centralized identity provider or broker | Introspection or trusted validation, caching and revocation behavior |
| **Signed JWT bearer token** | Distributed verification against a known issuer and keys | Signature, explicit algorithm, issuer, audience, time claims, permission, and key rotation |
| **Session cookie** | Browser app with server-managed session | Secure cookie flags, CSRF defence, session rotation and revocation |
| **mTLS** | Mutual service authentication where supported | Certificate issuance, validation, expiry, rotation, and mapping to principals |

**OAuth 2.0** is a family of delegated authorization flows. **OpenID Connect (OIDC)** adds an identity layer above OAuth. A browser sign-in usually redirects through an authorization server and uses authorization code with PKCE. The API receives an access token intended for that API. An ID token represents an authentication event to the relying client. Its audience and semantics differ from an API access token. Manage redirect URIs, state, nonce where required, and token storage through a vetted client and identity provider. The OAuth security BCP requires that clients avoid the resource owner password credentials grant. The FastAPI username/password JWT tutorial demonstrates framework building blocks. Use a suitable production identity flow rather than copying that grant into a new system. [OAuth security BCP, RFC 9700](https://www.rfc-editor.org/rfc/rfc9700.html) · [OpenID Connect Core](https://openid.net/specs/openid-connect-core-1_0.html) · [FastAPI JWT tutorial](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/)

### JWT verification without shortcuts

A signed JWT carries header, claims, and signature encoded for transport. Ordinary signed claims can be decoded by the holder; keep secrets and avoid unnecessary personal data in them. **Bearer** means possession allows use within the token's validity and policy. Treat bearer credentials as secrets. Use TLS. Validate the expected algorithm independent of untrusted header claims. For issuer-managed asymmetric signing, select from trusted issuer keys, handle rotation and unknown key IDs, and verify audience, issuer, expiry, and required claims. `kid` can select a key from a trusted set; it does not establish trust. Verify scopes and object access after token validation. [JWT, RFC 7519](https://www.rfc-editor.org/rfc/rfc7519.html) · [PyJWT API reference](https://pyjwt.readthedocs.io/en/stable/api.html)

**Local fixture.** This standalone script illustrates signature and audience checks using an ephemeral shared key. Install `PyJWT` to run it. In an OIDC-backed deployment, verify issuer-signed access tokens using keys established through the issuer's configuration. Keep token issuance in the identity system.

```python
from datetime import datetime, timedelta, timezone
import secrets

import jwt

key = secrets.token_bytes(32)
issuer = "https://identity.example.test/"
audience = "tickets-api"
now = datetime.now(timezone.utc)
token = jwt.encode(
    {"iss": issuer, "aud": audience, "sub": "user-17",
     "iat": now, "exp": now + timedelta(minutes=5), "scope": "tickets:read"},
    key,
    algorithm="HS256",
)


def verify(token_to_verify: str, expected_audience: str) -> dict:
    return jwt.decode(
        token_to_verify,
        key,
        algorithms=["HS256"],
        issuer=issuer,
        audience=expected_audience,
        options={"require": ["iss", "aud", "sub", "iat", "exp"]},
    )


claims = verify(token, audience)
assert claims["sub"] == "user-17"
try:
    verify(token, "billing-api")
except jwt.InvalidAudienceError:
    print("Rejected a token issued for a different API.")
else:
    raise AssertionError("Audience check was bypassed.")
```

`HTTPBearer` and `APIKeyHeader` parse incoming credentials, integrate with dependency injection, and describe the OpenAPI scheme. Parsing a credential is just the first step. Validate it and map a failure to your chosen protocol response. `Security` can carry OAuth scopes through dependencies and into the schema. The application still implements scope checks. Authentication errors can be shared across routes using one dependency. Object authorization should run when the resource access is known.

### Authorization at multiple levels

| Check | Question | Ticket example |
| --- | --- | --- |
| Authentication | Is the credential valid and usable? | Accept a verified integration key |
| Route permission | May this actor perform this kind of action? | A viewer can list, an editor can patch |
| Tenant or object permission | Can they access this ticket specifically? | The ticket belongs to the authenticated team |
| Field permission | Which fields can be read or written? | A public view omits internal audit notes |
| State-dependent rule | Is this action currently allowed? | The ticket is open and its version still matches |

Test denied cases directly. Use a principal A to read, list, and modify B's resource, then verify storage is unchanged. Use both shifted IDs and query filters. Verify list, export, nested resources, and background jobs as well as item reads. A 404 can avoid confirming that an out-of-scope ID exists. Apply the rule consistently and still log an appropriate event in protected audit records.

### Browser sessions and password handling

Use `Secure` and `HttpOnly` cookies for session credentials where applicable, and select `SameSite` and scope with the actual browser flow in mind. Cookies may be attached automatically by the browser, so protect state-changing operations against CSRF using a framework-supported token or origin-based design appropriate to the app. CORS alone is insufficient for this. A bearer token stored in browser-readable storage can be exposed by script injection; evaluate the frontend threat model and session architecture. [OWASP Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) · [OWASP CSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)

If your service owns passwords, use a maintained password hashing library with an adaptive hash such as Argon2id, salts, and a settings policy calibrated for the deployment. Rehash on later successful authentication when the policy changes. Use rate limits, vetted reset flows, session revocation, careful logging, and consistent account-facing errors. Hash a high-entropy API key under an appropriate storage design and support rotation. User passwords and random API tokens have different entropy and verification requirements. [OWASP Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) · [Bearer token usage, RFC 6750](https://www.rfc-editor.org/rfc/rfc6750.html)

---


## 11. Middleware, CORS, and request boundaries

**Middleware** wraps the application and can inspect or modify requests and responses. Use it for transport-level concerns that apply across routes, such as CORS, request IDs, metrics, trusted hosts, and broad request limits. Dependencies work well for route-aware requirements like authentication and permissions. Exception handlers translate failures into the API's error contract.

### Order and visibility

Incoming requests pass through outer middleware first. Responses pass back through those layers in reverse. The last custom middleware added through the usual app stack is outermost among those layers. Framework error middleware can still wrap them. If a middleware needs to cover responses generated by the entire application, including server errors, reason about the full stack and test that case. Starlette documents wrapping the entire app for global CORS enforcement when needed. [FastAPI middleware](https://fastapi.tiangolo.com/tutorial/middleware/) · [Starlette middleware](https://www.starlette.dev/middleware/)

```python
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request

app = FastAPI()


@app.middleware("http")
async def request_metadata(request: Request, call_next):
    request.state.request_id = uuid4().hex
    started = perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Handler-Time-Ms"] = f"{(perf_counter() - started) * 1000:.1f}"
    return response
```

The example reports time until a response is available to that middleware. For streamed responses, measure completion and byte counts at an ASGI message boundary or in the stream itself. Consider pure ASGI middleware for low-level receive/send wrapping or context propagation needs. Avoid storing request-specific information on a shared middleware instance. When accepting incoming request IDs, validate a safe length and character set or issue your own. Keep IDs useful for tracing without treating them as credentials.

### CORS in a browser

An **origin** consists of scheme, host, and port. `http://localhost:5173` and `http://localhost:8000` are distinct. A browser consults CORS headers before making some cross-origin requests or allowing frontend JavaScript to read results. It may first send an `OPTIONS` preflight when the real method, headers, or content type require it. Server-to-server clients generally do not enforce browser CORS rules.

```python
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://dashboard.example.test"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "If-Match"],
    expose_headers=["ETag", "Location", "X-Request-ID"],
)
```

**Debugging example.** The browser can send a PATCH successfully but JavaScript cannot read the response ETag. Add `ETag` to exposed response headers. If the preflight itself fails, inspect the exact `Origin`, `Access-Control-Request-Method`, and `Access-Control-Request-Headers`. Configure explicit allowed origins and headers for credentialed browser clients. CORS governs browser access to responses and preflight behavior. Authentication, authorization, and CSRF protection are independent checks. [FastAPI CORS](https://fastapi.tiangolo.com/tutorial/cors/)

### Request limits and trust boundaries

- Set body, upload, concurrency, and timeout limits at appropriate layers. A client-provided `Content-Length` can be absent or misleading. For large data, protect the parser and upstream buffers as well as any handler-level limits.
- Trust proxy headers only from known proxies or authenticated infrastructure. Configure canonical allowed hosts and forwarded-header handling when appropriate. A direct client should not be able to claim an arbitrary external scheme, IP, or host.
- Avoid dense logging of request bodies. Redact authorization, cookies, reset tokens, private fields, and database parameters. Prefer bounded structured logs with route, status, duration, and correlation ID.
- Apply service quotas to authenticated actors or suitable shared keys. In-memory rate limits are per process. For a distributed policy, use an edge service or shared atomic store and define its behavior when the store fails. Choose rate limits and retry hints by route and cost.

---

## 12. Files, streaming, and WebSockets

| Pattern | Direction and lifetime | Good fit |
| --- | --- | --- |
| Ordinary JSON | One request and one finite response | CRUD and small query results |
| Multipart upload | Client uploads one body with named parts | Files with simple metadata |
| Download or streaming response | Server emits a finite or long-lived series of bytes | Large export, NDJSON, model output, or a stored file |
| Server-sent events (SSE) | Server sends text events over an HTTP response | Notifications and progress with browser reconnection support |
| WebSocket | Bidirectional message exchange after upgrade | Interactive updates that need both parties to send continuously |

### File upload and download

Accept multipart input with `UploadFile` and install `python-multipart`. Compared with declaring a `bytes` file directly, the upload object provides a spooled file interface that can spill to disk. Async read methods are awaitable. The submitted name and media type are client-controlled metadata. Validate permitted sizes and content as appropriate and derive any storage key on the server.

```python
import hashlib

from fastapi import FastAPI, HTTPException, UploadFile

app = FastAPI()


@app.post("/uploads/checksum")
async def checksum(file: UploadFile):
    limit = 2 * 1024 * 1024
    size = 0
    digest = hashlib.sha256()
    try:
        while chunk := await file.read(64 * 1024):
            size += len(chunk)
            if size > limit:
                raise HTTPException(status_code=413, detail="File exceeds 2 MiB")
            digest.update(chunk)
        return {"size_bytes": size, "sha256": digest.hexdigest()}
    finally:
        await file.close()
```

This endpoint hashes a permitted upload without choosing a save path or parsing file content. Its per-file limit runs after multipart parsing. To protect upstream resources, apply request and parser limits before or during parsing. For large direct-to-storage uploads, scope credentials to the expected object key and expiration, then validate completion before indexing or displaying the object. When serving an existing file, authorize access before choosing a server-controlled path. `FileResponse` can handle file-oriented responses. For generated data, use a stream or return a short-lived authorized download reference. [FastAPI request files](https://fastapi.tiangolo.com/tutorial/request-files/) · [FastAPI custom responses](https://fastapi.tiangolo.com/advanced/custom-response/)

### Streaming and partial failure

```python
import asyncio
import json

from fastapi import FastAPI
from fastapi.responses import StreamingResponse

app = FastAPI()


async def generate_rows():
    for row_id in range(1, 4):
        yield json.dumps({"id": row_id, "status": "ready"}) + "\n"
        await asyncio.sleep(0.05)


@app.get("/exports/stream", response_class=StreamingResponse)
async def stream():
    return StreamingResponse(generate_rows(), media_type="application/x-ndjson")
```

NDJSON uses one complete JSON value per line, so each line can be parsed separately. An HTTP client may receive line pieces across several network chunks. Parse framing rather than treating every network chunk as one record. When the stream has sent headers, an exception generally cannot replace the response with a clean HTTP 500. Define how clients recognize completion, partial output, or an in-band error. Acquire and release any streaming cursor in the generator's lifetime. Avoid retaining whole exports in memory.

**SSE** commonly uses `Content-Type: text/event-stream` and message frames such as `data: {"progress":25}` followed by a blank line. `id` can help resume from an event position. Plan heartbeat, reconnection, and buffer behavior. **Backpressure** means a producer must slow or drop work when a consumer cannot keep up. Bound queues. Decide what to do with slow receivers, and check proxy buffering, idle timeouts, and graceful shutdown. [HTML server-sent events](https://html.spec.whatwg.org/multipage/server-sent-events.html) · [Starlette responses](https://www.starlette.dev/responses/)

### WebSocket lifecycle

Establish identity, origin policy, and permission before accepting access to protected channels. Receive a validated message, check permissions for its requested action, send a structured result, and handle disconnects. Use message-size limits and timeouts. Browsers use a WebSocket API with different credential options from ordinary fetch. Verify Origin explicitly where browser-origin protection is required, especially with cookies. Design principals and topic subscriptions to survive reconnects. With several workers, use a broker or shared service for cross-process fan-out. [FastAPI WebSockets](https://fastapi.tiangolo.com/advanced/websockets/) · [Starlette WebSockets](https://www.starlette.dev/websockets/)

```python
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI()


@app.websocket("/ws/demo")
async def echo_demo(socket: WebSocket):
    await socket.accept()
    try:
        while True:
            message = await socket.receive_text()
            await socket.send_json({"length": len(message)})
    except WebSocketDisconnect:
        return
```

This local example measures the length of a text message. For a live Uvicorn server that runs it, install the server's WebSocket support, for example `websockets`. A production protocol typically defines message types, payload schema, authentication, size limits, error actions, and appropriate close behavior. Use `ws://` only for local/plain testing where intended and `wss://` for TLS.

---

## 13. Background jobs and external services

### Choose the execution pattern

| Pattern | When it fits | Failure behavior |
| --- | --- | --- |
| Inline work | The response depends on the result and the latency fits the request | Return a known outcome before responding |
| FastAPI `BackgroundTasks` | Small best-effort work attached to one response | Runs in the application process after the response. Process failure can lose it. |
| Durable job queue | Long, expensive, retryable, or required work | Persists work for a worker and needs status, retry, and deduplication semantics |
| Scheduler | Work starts from time or a recurring rule | Needs ownership or coordination across replicas |
| Transactional outbox | A write and an eventual event must be synchronized | Stores the event in the same DB transaction and publishes it with retry |

**BackgroundTasks example.** A server may include an optional post-response diagnostic event where loss is acceptable. Send an authenticated scoped identifier and open resources inside the task. A request-scoped session or file may already be cleaned up. Starlette executes multiple response tasks in order, and an exception can prevent later tasks from running. Work needed for the success contract belongs in a tracked durable path. [FastAPI background tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/) · [Starlette background tasks](https://www.starlette.dev/background/)

### Durable jobs as an HTTP contract

For `POST /exports`, validate the request and permission, persist a job, and reply `202 Accepted` with its identifier and a link to `GET /exports/{id}`. Define states such as `queued`, `running`, `succeeded`, and `failed`, plus any supported cancellation states. Recheck authorization for status and downloads. Use a deadline, internal attempt counter, and operator-visible failure reason. Reserve client-facing messages for safe, actionable detail.

Many queues deliver work at least once under some failure conditions. A worker can complete a write and crash before acknowledging the message. Design an idempotent operation or a durable deduplication key. For an outbox publisher, mark events consistently and tolerate duplicate delivery at the consumer. A transaction saving a ticket and an outbox row can avoid the gap where the ticket commits but the event is never queued.

### External HTTP calls and retries

Use one lifecycle-managed client per process or suitable context, with connection reuse and limits. Snap timeouts to the caller's deadline. Model an upstream dependency's status codes, rate limits, JSON shape, and outages. Do not expose raw third-party responses by default. Where possible, configure destination hosts in trusted settings. If an API must fetch arbitrary user-provided URLs, constrain egress and the allowed destinations, redirects, and address resolution to avoid reaching internal services. [HTTPX clients](https://www.python-httpx.org/advanced/clients/) · [HTTPX timeouts](https://www.python-httpx.org/advanced/timeouts/) · [OWASP SSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)

**Worked retry budget.** Suppose a user request allows 2 seconds. Reserve 0.4 for application and response work. The upstream call has 1.6 seconds. An initial 0.65-second attempt, 0.10-second delay, and a second 0.65-second attempt use 1.40 seconds, leaving 0.20 seconds of upstream slack. The arithmetic needs to use wall-clock budgets that capture connection pool waits as well as I/O. Retry only known transient failures and safely repeatable requests. Use exponential backoff with jitter, respect appropriate `Retry-After` hints, and cap the total. A circuit breaker can temporarily avoid an unhealthy dependency so requests fail or degrade predictably.

---

## 14. Testing FastAPI applications

A useful test suite verifies the API from the same entry point clients use and isolates business rules that are easier to test directly. Route function calls alone skip dependency injection, request validation, response filtering, middleware, exception handling, and status headers.

| Layer | What to test | Example |
| --- | --- | --- |
| Unit | Pure calculations and business decisions | Quote rounding, allowed state transitions |
| HTTP integration | Routing, validation, auth dependencies, database behavior, and headers | Unknown query value, expired token, stale `If-Match` |
| Contract | Public OpenAPI and actual responses | 201 schema, security requirements, documented error shape |
| Real dependency | Behavior of the deployed database, cache, queue, or provider | Transaction isolation and retry on aborted attempts |
| End to end | Network, proxies, TLS, identity, and deployment wiring | Browser preflight across real origins, readiness, and staged rollout |

### A synchronous test for the first lab

Save these lines as `test-requirements.txt` next to Chapter 6's lab, then run `python -m pip install -r test-requirements.txt` with the lab's interpreter. Current Starlette TestClient uses `httpx2`. This handbook also installs `httpx` for its direct async client examples and compatibility with older TestClient versions.

```text
httpx>=0.28,<1
httpx2>=2,<3
pytest>=8,<10
asgi-lifespan>=2.1,<3
```

Save this as `test_main.py` next to the lab's `main.py`. Run `python -m pytest -q` using the environment's interpreter.

```python
from fastapi.testclient import TestClient

from main import app


def test_quote_success_and_strict_validation():
    with TestClient(app) as client:
        result = client.post(
            "/quotes",
            json={"quantity": 3, "unit_price_cents": 199, "tax_bps": 500},
        )
        assert result.status_code == 200
        assert result.json() == {
            "currency": "USD", "subtotal_cents": 597,
            "tax_cents": 30, "total_cents": 627,
        }
        failure = client.post("/quotes", json={"quantity": "3", "unit_price_cents": 199})
        assert failure.status_code == 422


def test_request_and_openapi_contract():
    with TestClient(app) as client:
        result = client.get("/items/42", params={"include_details": "true"})
        assert result.json() == {"id": 42, "include_details": True}
        assert client.get("/items/0").status_code == 422
        schema = client.get("/openapi.json").json()
        assert "post" in schema["paths"]["/quotes"]
```

`TestClient` is a synchronous interface that runs the ASGI app for the request. Enter it as a context manager to run startup and shutdown. It normally raises server exceptions to make test failures clear. `raise_server_exceptions=False` is useful when deliberately asserting the external 500 response. [FastAPI testing](https://fastapi.tiangolo.com/tutorial/testing/) · [Starlette TestClient](https://www.starlette.dev/testclient/)

### Async tests and overrides

If a test itself must await a database or an async service, use `httpx.AsyncClient` with `ASGITransport`. Install `asgi-lifespan` for the explicit lifecycle used below. The AnyIO pytest plugin runs the async function. The fixture selects asyncio for this project.

```python
import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient

from main import app


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_health_async():
    async with LifespanManager(app) as manager:
        transport = ASGITransport(app=manager.app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health")
    assert response.json() == {"status": "ok"}
```

Save it as `test_async.py` next to Chapter 6's lab and run the tests with the same interpreter. To replace a dependency, assign `app.dependency_overrides[original] = replacement` before issuing requests and restore it in fixture cleanup. The key is the original callable used in the route dependency graph. Use overrides for clocks, fake external clients, or isolated settings. Keep separate tests with actual authentication and database integrations so replacing a dependency cannot hide a critical defect. [FastAPI async tests](https://fastapi.tiangolo.com/advanced/async-tests/) · [Testing dependency overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/) · [HTTPX transports](https://www.python-httpx.org/advanced/transports/)

### Design the negative cases

- Verify the status, headers, body, and important side effects. A 401 should keep its challenge when your handler customizes errors. A 204 should have no content.
- Verify tenant separation in item fetch, list, update, delete, nested lists, and export. Confirm unauthorized attempts leave storage unchanged.
- Give each database test an isolated schema, transaction, or file. Use the production engine for locking and type-specific tests. SQLite provides a convenient lab but differs from PostgreSQL.
- Test zero and maximum page sizes, empty records, explicit null versus omitted fields, duplicates, boundary dates, inconsistent cursors, wrong content type, and missing or stale conditional headers.
- Simulate timeouts, partial failures, and retries with mock transports or controlled fakes. Exercise connection, lifecycle, and network behavior in separate integration tests.
- Run tests in CI with a resolved dependency set, and verify the same dependency update plan against the deployment image.

---


## 15. OpenAPI, compatibility, and versioning

**OpenAPI** describes an HTTP API in a machine-readable format. A document can define paths, methods, operation IDs, parameters, request bodies, response codes, media types, schemas, security, and examples. FastAPI normally exposes `/openapi.json` and serves interactive docs backed by it. Contract definitions matter to client generation, tests, documentation, and compatibility review. Inspect the document produced by your app and the OpenAPI version it declares. [OpenAPI Specification](https://spec.openapis.org/oas/latest.html) · [FastAPI metadata and docs URLs](https://fastapi.tiangolo.com/tutorial/metadata/)

### Document what the service actually sends

- Give operations stable route names and, when clients depend on generated methods, intentional `operation_id` values. Keep operation IDs unique.
- Declare response models and statuses, and use `responses` for other outcomes such as 404, 409, or 412. Document headers such as `Location`, `ETag`, `Retry-After`, and pagination links when clients depend on them.
- Use examples for an ordinary request, a boundary case, and a useful error. Document how partial updates interpret omitted fields and null values.
- Give authentication schemes accurate names and requirements. Review actual routes and policy. Docs visibility and route auth are independent.
- Validate the generated schema during CI. Also test wire responses. Adding a `responses` entry documents an outcome. Implementation still needs to return that shape.

```python
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI()


class Missing(BaseModel):
    detail: str


@app.get(
    "/widgets/{widget_id}",
    operation_id="getWidget",
    responses={404: {"model": Missing, "description": "Widget is not available"}},
)
def get_widget(widget_id: int):
    if widget_id != 1:
        raise HTTPException(status_code=404, detail="Widget not found")
    return {"id": 1}
```

The 404 model matches FastAPI's default `detail` body in this example. If an application switches to a custom problem-details handler, update the media type and schema in the contract. [FastAPI additional responses](https://fastapi.tiangolo.com/advanced/additional-responses/) · [Path operation configuration](https://fastapi.tiangolo.com/tutorial/path-operation-configuration/)

### Change management

| Change | Why compatibility needs review |
| --- | --- |
| Add optional request field | Existing clients can omit it. Confirm the default preserves their behavior. |
| Add response field | Often compatible for tolerant readers. Strict schema clients may reject it. |
| Add enum member | Some generated clients or exhaustive switches cannot handle it. |
| Remove field, rename it, or change its type | Existing clients may fail to parse or send it. |
| Change a success status or exact header contract | Client retries, parsing, or caching may change. |
| Change field meaning without changing type | Schema diff may miss a serious behavior break. |
| Add payment, permission, or side-effect behavior | Existing calls may have different effects or access. Review the service contract. |

Versioning can use a base path such as `/v1` or a media-type/header strategy. A path prefix is easy to inspect and route. Whatever you choose, define which change types require a new version, publish coexistence and sunset dates, and collect usage by version. Separate changes to a DB schema from changes to an external API. You can evolve storage while keeping the same request and response contracts. Use schema diffs plus consumer and behavioral tests.

### Content negotiation and partial errors

When an endpoint offers JSON and CSV, define how clients select an output, how unsupported media are reported, and how caches vary. FastAPI can send different representations using explicit responses. The app or framework integration must implement the agreed negotiation logic. Bulk requests need additional decisions about per-item results vs an all-or-nothing transaction. A `207` status has defined WebDAV semantics. Many JSON bulk APIs document a normal success response with explicit per-item status or a single atomic failure. Pick a clear contract that clients can retry safely.

---

## 16. Deployment, performance, and observability

### From development to production

1. **Resolve and record dependencies.** Use an isolated environment. Lock a tested Python and dependency resolution and scan and update it as part of regular maintenance.
2. **Build a reproducible artifact.** Use a versioned container image or deployment bundle. Externalize runtime settings and keep credentials out of build layers.
3. **Apply migrations in a coordinated step.** Test compatibility across current and next application versions before schema contraction.
4. **Start bounded workers.** Give each worker normal startup and shutdown. Set expected memory, request limits, allowed trusted proxies, and graceful timeout.
5. **Observe a canary.** Compare error rates, DB pool usage, request and tail latency, and key user outcomes against the previous version. Define exact rollback triggers.

Use a production supervisor or platform for restarts. Uvicorn can run several worker processes on a host. Replicated container deployments often scale with one Uvicorn process per container and an external orchestrator. Either approach changes how many independent engines, clients, caches, and loaded models exist. Never assume a global Python variable is shared across workers. [FastAPI worker deployment](https://fastapi.tiangolo.com/deployment/server-workers/) · [FastAPI in containers](https://fastapi.tiangolo.com/deployment/docker/)

### A container for the first lab

In the quote lab directory, create a `requirements.txt` from that lab's tested environment. A shared project can use a lock generator that includes hashes and platform targets. Run the freeze command with that lab's environment activated or substitute its interpreter path.

```bash
python -m pip freeze > requirements.txt
```

Save the block below as `Dockerfile` in the same directory. It copies the quote lab's `main.py` and binds to all interfaces inside the container. The published port below is restricted to the host's loopback interface. Use a production image policy and managed TLS for deployment.

```dockerfile
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1
WORKDIR /app
RUN useradd --create-home --uid 10001 apiuser

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY main.py .
USER apiuser
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

```bash
docker build -t quote-api .
docker run --rm -p 127.0.0.1:8000:8000 quote-api
```

Use a lock that works for the Linux container architecture. A freeze from a different OS may include platform-specific packages, so resolve for the target if needed. Pin an image digest in a reproducible build pipeline when your release process supports it. The commands expect a running Docker engine. [Docker build best practices](https://docs.docker.com/build/building/best-practices/)

### Proxies, TLS, health, and shutdown

A reverse proxy can terminate TLS and communicate the original scheme and client metadata to the app. Configure the server to accept forwarded headers from only trusted proxy addresses and ensure the proxy overwrites or sanitizes incoming claims. A prefix-stripping proxy may expose `https://api.example.test/service` and forward internal paths without `/service`. Set ASGI `root_path` according to the deployment and test generated links and redirects. Prefix routing within the app and an external `root_path` solve different layers of the problem. [FastAPI behind a proxy](https://fastapi.tiangolo.com/advanced/behind-a-proxy/) · [Uvicorn settings](https://www.uvicorn.org/settings/)

- **Liveness** checks whether the process can still make basic progress. Restarting every app process because a shared database is briefly unavailable can intensify an outage.
- **Readiness** indicates if this instance should receive traffic. Include essential dependency checks if they reflect ability to serve and are themselves bounded and lightweight.
- **Startup** may need a separate allowance when loading state takes longer than ordinary health checks.
- **Graceful shutdown** stops accepting new work, drains or cancels in-flight work within deadlines, and closes clients and pools. For WebSockets and streams, set a reconnect or resume policy.
- **Capacity guardrails** include request/body limits, worker memory, DB connection budgets, queues, concurrency limits, and upstream timeouts. Test failure modes when limits are reached.

### Observe requests without leaking content

| Signal | Collect | Keep it useful |
| --- | --- | --- |
| **Logs** | Route template, status, duration, safe correlation ID, and controlled error class | Redact credentials and unnecessary data. Protect access and retention. |
| **Metrics** | Request rate, error rate, latency histograms, saturation, pool waits, worker utilization | Use bounded labels. Choose `/tickets/{ticket_id}` over each actual ticket path. |
| **Traces** | HTTP request and outbound DB or service spans | Propagate trace context safely and review attributes for sensitive data. |
| **Business events** | Created, rejected, completed, or unauthorized outcomes under the app's contract | Distinguish technical success from actual task success. |

Write an **SLI** for the observed property and an **SLO** for its target. “99% of authorized GET requests return successfully within 300 ms over 30 days at the agreed load” defines a latency and success target for a specified population. Agree on counting for client errors, planned maintenance, and canceled requests. Use latency percentiles and histograms to detect a slow tail. Averages can look healthy while pool contention harms a subset. [OpenTelemetry Python](https://opentelemetry.io/docs/languages/python/) · [Prometheus metric and label naming](https://prometheus.io/docs/practices/naming/)

### Optimize after locating the bottleneck

1. Exercise representative routes with realistic payloads, concurrency, and proportion of writes. Capture p50, p95, p99, throughput, and timeout or error rate.
2. Locate time spent in queuing, auth, body parsing, connection wait, query execution, upstream calls, serialization, and network transfer.
3. Change one likely cause at a time. Improve indexes and query count if the DB dominates. Use pagination if response size dominates. Fix blocking on an event loop if all routes stall together.
4. Check cost and load shifting. More Uvicorn workers increase potential DB connections and memory. Larger pools can send more simultaneous load to the database. Increased concurrency can raise tail latency after a bottleneck saturates.
5. Compare with an identical workload and monitor production after rollout. Preserve correctness, authorization, and error handling while tuning.

---

## 17. Troubleshooting by symptom

Start with a reproducible request. Record the method, path, query characters, content type, expected principal, status, error body, and request ID. Avoid logging secrets in a shared reproduction. Compare `/openapi.json`, the client request, and server traces.

| Symptom | First checks | Common correction |
| --- | --- | --- |
| `Could not import module "main"` | Working directory, import string, virtual environment, underlying traceback | Start from the intended directory and run `python -m uvicorn main:app` with the same interpreter used for install |
| 404 for a seemingly valid route | Router prefix, include order, proxy rewrite, trailing slash, and resource scope | Inspect registered paths and requested URL. Check whether a 404 is an intentionally hidden resource. |
| 422 on an expected request | Error location and source. Check path, query, body nesting, content type, and strict fields. | Match the documented source and JSON shape. Use `Body(embed=True)` only when the wrapped contract is wanted. |
| 405 from a client or preflight | Actual method, `Allow`, CORS configuration, and redirects | Use the intended method and allow configured preflights. |
| Response validation error | Actual returned keys, types, lazy attributes, and declared output schema | Serialize the promised shape while required data is loaded. |
| Tests fail because app state is missing | Whether startup ran, and whether test and app run in compatible loops | Use `with TestClient(app)` or an explicit async lifespan context. |
| `database is locked` in SQLite | Concurrent writers, transaction duration, journal mode, shared volume behavior | Shorten transactions and test on the real deployment database when high concurrent writes are required. |
| Empty or missing tables with in-memory SQLite | Whether each connection received a separate in-memory database | Use a temporary file or the documented shared-connection test setup. |
| 401 or 403 when a token looks valid | Header scheme, token audience/issuer/expiry, ACL, and gateway behavior | Compare trusted verification configuration and audit reason. Avoid printing raw credentials. |
| Browser reports a CORS problem | Actual response, preflight, cross-origin redirect, credentials, and exposed headers | Reproduce with browser network tools. Confirm exact origin and configure auth and CSRF separately. |
| Every route stalls together | Event-loop lag, sync I/O in async handlers, CPU usage, worker count | Move the blocking work to an appropriate bounded execution path. |
| p95 increases as traffic grows | Pool wait, slow queries, blocked threads, retries, queue depth | Fix the first saturated resource and retest. |
| Streams arrive all at once | Client parser, proxy buffering, compression, read timeouts, generator cadence | Test through the real proxy and client. Use explicit streaming-friendly settings. |
| Proxy links have the wrong scheme or prefix | Trusted proxy list, Host, forwarded scheme, `root_path` | Align the externally visible path and scheme with current proxy behavior. |

**One isolation example.** A PATCH works with a command-line HTTP client but fails in the browser. Check whether the browser sent the PATCH at all. If only `OPTIONS` appears, debug preflight. If PATCH returns 200 and JavaScript receives a missing ETag, inspect `Access-Control-Expose-Headers`. If the app returns 412, compare the observable ETag and the supplied precondition. Each result directs the investigation to a different layer.

---


## 18. Capstone: Build a ticket API

This lab combines typed requests, an application factory, lifespan-managed storage, tenant-scoped API keys, cursor pagination, and optimistic concurrency. It uses a local SQLite file for persistence. Two demo teams have different credentials. Clients can create, list, read, patch, and delete only their own team's tickets.

### The contract

| Route | Inputs | Success |
| --- | --- | --- |
| `GET /health/live` | No credential required | 200 process health |
| `POST /tickets` | Bearer key and JSON `title` | 201 with ticket, `Location`, and `ETag` |
| `GET /tickets` | Bearer key, optional `limit` and `after` | 200 page with items and `next_after` |
| `GET /tickets/{ticket_id}` | Bearer key | 200 with ticket and `ETag` |
| `PATCH /tickets/{ticket_id}` | Bearer key, `If-Match`, and nonempty patch | 200 with updated ticket and new `ETag` |
| `DELETE /tickets/{ticket_id}` | Bearer key and `If-Match` | 204 with an empty body |

Valid team credentials are required for all ticket operations. Tickets outside the principal's team are invisible. The precondition syntax in this lab intentionally accepts a single strong numeric tag such as `"1"`. General-purpose HTTP clients and APIs can implement the full `If-Match` grammar, including lists and wildcard semantics when applicable. Missing `If-Match` returns 428 and a stale visible tag returns 412. Invalid patch values, unknown inputs, and empty writes are rejected. The pagination cursor is a visible resource ID within a fixed ascending sort. Each page reapplies team scope. The lab does not offer snapshot pagination.

### Set up the lab directory

Create a separate directory such as `ticket-api` and create a virtual environment as in Chapter 6. Save these lines as `requirements.txt` and install with the environment's `python -m pip install -r requirements.txt`.

```text
fastapi>=0.121,<1
uvicorn>=0.35,<1
pydantic>=2.11,<3
pydantic-settings>=2.10,<3
SQLAlchemy>=2.0,<2.1
typing-extensions>=4.12,<5
httpx>=0.28,<1
httpx2>=2,<3
pytest>=8,<10
```

### Implement the application

Save the following as `ticket_api.py`. The app constructs its engine and verifies settings inside lifespan. Each request creates one session. The update and delete predicates include ticket ID, team, and expected version. Before returning a write success, the transaction commits.

```python
from collections.abc import Iterator
from contextlib import asynccontextmanager
import hashlib
from pathlib import Path as FilePath
import re
import secrets
from typing import Annotated, Literal, Never

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Path, Query, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, SecretStr, StringConstraints, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import CheckConstraint, Index, String, URL, and_, create_engine, delete, select, update
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from typing_extensions import TypedDict

MAX_ID = 2**63 - 1
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
TicketStatus = Literal["open", "closed"]
TicketId = Annotated[int, Path(ge=1, le=MAX_ID)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TICKETS_", hide_input_in_errors=True)
    database_file: FilePath = FilePath("tickets.db")
    alpha_key: SecretStr
    beta_key: SecretStr

    @model_validator(mode="after")
    def validate_keys(self):
        values = [self.alpha_key.get_secret_value(), self.beta_key.get_secret_value()]
        if any(re.fullmatch(r"[A-Za-z0-9_-]{32,256}", value) is None for value in values):
            raise ValueError("Use URL-safe bearer keys of 32 to 256 characters.")
        if secrets.compare_digest(values[0], values[1]):
            raise ValueError("Configure distinct team credentials.")
        return self


class TicketCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title


class TicketPatch(TypedDict, total=False):
    __pydantic_config__ = ConfigDict(extra="forbid", json_schema_extra={"minProperties": 1})
    title: Title
    status: TicketStatus


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: Title
    status: TicketStatus
    version: int


class TicketPage(BaseModel):
    items: list[TicketOut]
    next_after: int | None


class ApiError(BaseModel):
    detail: str


class Base(DeclarativeBase):
    pass


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        CheckConstraint("length(title) BETWEEN 1 AND 120", name="ck_ticket_title_length"),
        CheckConstraint("status IN ('open', 'closed')", name="ck_ticket_status"),
        CheckConstraint("version >= 1", name="ck_ticket_version"),
        Index("ix_tickets_team_id_id", "team_id", "id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(6), default="open")
    version: Mapped[int] = mapped_column(default=1)


bearer = HTTPBearer(auto_error=False, scheme_name="TeamBearerKey")


def key_digest(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


def get_team(
    request: Request,
    auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if auth is not None and len(auth.credentials) <= 256:
        submitted = key_digest(auth.credentials)
        for team_id, expected in request.app.state.key_digests.items():
            if secrets.compare_digest(submitted, expected):
                return team_id
    raise HTTPException(
        status_code=401,
        detail="Valid bearer credentials are required",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


def require_version(
    value: Annotated[str | None, Header(alias="If-Match", description="Required for writes")] = None,
) -> int:
    if value is None:
        raise HTTPException(status_code=428, detail="Send the ticket ETag in If-Match")
    match = re.fullmatch(r'"([1-9][0-9]{0,17})"', value.strip())
    if match is None:
        raise HTTPException(status_code=400, detail="Expected one quoted numeric ETag")
    return int(match.group(1))


Team = Annotated[str, Depends(get_team)]
Db = Annotated[Session, Depends(get_session, scope="function")]
ExpectedVersion = Annotated[int, Depends(require_version)]

AUTH_FAILURE = {
    401: {
        "model": ApiError,
        "description": "Invalid or missing credentials",
        "headers": {"WWW-Authenticate": {"schema": {"type": "string"}}},
    }
}
ABSENT = {404: {"model": ApiError, "description": "Ticket is not visible"}}
CONDITIONAL_ERRORS = {
    **ABSENT,
    400: {"model": ApiError, "description": "Invalid If-Match format"},
    412: {"model": ApiError, "description": "Ticket changed"},
    428: {"model": ApiError, "description": "If-Match required"},
}
ETAG_HEADER = {"ETag": {"description": "Current version tag", "schema": {"type": "string"}}}


def visible_ticket(team: str, ticket_id: int):
    return and_(Ticket.team_id == team, Ticket.id == ticket_id)


def reject_missing() -> Never:
    raise HTTPException(status_code=404, detail="Ticket not found")


def reject_failed_write(session: Session, team: str, ticket_id: int) -> Never:
    exists = session.scalar(select(Ticket.id).where(visible_ticket(team, ticket_id)))
    if exists is None:
        reject_missing()
    raise HTTPException(status_code=412, detail="Ticket changed. Read it and retry with its current ETag.")


def set_etag(response: Response, ticket: TicketOut) -> None:
    response.headers["ETag"] = f'"{ticket.version}"'


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = settings if settings is not None else Settings()
        engine = create_engine(
            URL.create("sqlite", database=str(config.database_file)),
            connect_args={"check_same_thread": False},
        )
        try:
            Base.metadata.create_all(engine)
            app.state.session_factory = sessionmaker(engine)
            app.state.key_digests = {
                "alpha": key_digest(config.alpha_key.get_secret_value()),
                "beta": key_digest(config.beta_key.get_secret_value()),
            }
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="Ticket API", version="1.0.0", lifespan=lifespan)
    router = APIRouter(responses=AUTH_FAILURE)

    @app.get("/health/live")
    def live():
        return {"status": "ok"}

    @router.post(
        "/tickets", status_code=201, response_model=TicketOut,
        responses={201: {"headers": {
            **ETAG_HEADER, "Location": {"schema": {"type": "string"}},
        }}},
    )
    def create_ticket(payload: TicketCreate, response: Response, team: Team, session: Db):
        row = Ticket(team_id=team, title=payload.title)
        session.add(row)
        session.flush()
        result = TicketOut.model_validate(row)
        session.commit()
        response.headers["Location"] = f"/tickets/{result.id}"
        set_etag(response, result)
        return result

    @router.get("/tickets", response_model=TicketPage)
    def list_tickets(
        team: Team,
        session: Db,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        after: Annotated[int, Query(ge=0, le=MAX_ID)] = 0,
    ):
        rows = session.scalars(
            select(Ticket)
            .where(Ticket.team_id == team, Ticket.id > after)
            .order_by(Ticket.id)
            .limit(limit + 1)
        ).all()
        items = [TicketOut.model_validate(row) for row in rows[:limit]]
        next_after = items[-1].id if len(rows) > limit else None
        return TicketPage(items=items, next_after=next_after)

    @router.get(
        "/tickets/{ticket_id}", response_model=TicketOut,
        responses={**ABSENT, 200: {"headers": ETAG_HEADER}},
    )
    def get_ticket(ticket_id: TicketId, response: Response, team: Team, session: Db):
        row = session.scalar(select(Ticket).where(visible_ticket(team, ticket_id)))
        if row is None:
            reject_missing()
        result = TicketOut.model_validate(row)
        set_etag(response, result)
        return result

    @router.patch(
        "/tickets/{ticket_id}", response_model=TicketOut,
        responses={**CONDITIONAL_ERRORS, 200: {"headers": ETAG_HEADER}},
    )
    def patch_ticket(
        ticket_id: TicketId, payload: TicketPatch, response: Response,
        team: Team, session: Db, expected_version: ExpectedVersion,
    ):
        if not payload:
            raise HTTPException(status_code=422, detail="Supply at least one field")
        scope = visible_ticket(team, ticket_id)
        outcome = session.execute(
            update(Ticket)
            .where(scope, Ticket.version == expected_version)
            .values(**payload, version=Ticket.version + 1)
        )
        if outcome.rowcount != 1:
            reject_failed_write(session, team, ticket_id)
        row = session.scalars(select(Ticket).where(scope)).one()
        result = TicketOut.model_validate(row)
        session.commit()
        set_etag(response, result)
        return result

    @router.delete("/tickets/{ticket_id}", status_code=204, responses=CONDITIONAL_ERRORS)
    def delete_ticket(ticket_id: TicketId, team: Team, session: Db, expected_version: ExpectedVersion):
        outcome = session.execute(
            delete(Ticket).where(
                visible_ticket(team, ticket_id), Ticket.version == expected_version
            )
        )
        if outcome.rowcount != 1:
            reject_failed_write(session, team, ticket_id)
        session.commit()
        return Response(status_code=204)

    app.include_router(router)
    return app


app = create_app()
```

SQLite permits use of a connection from different threads under this driver setting. Each session still belongs to one request and is used sequentially. `scope="function"` releases it before the response is sent. Returning validated plain output models avoids needing a live session during response serialization. A `TypedDict` with optional keys lets the patch omit fields while rejecting explicit null values. Body validation checks the field types, and the handler rejects an empty patch. Its 422 error and the framework's validation 422 can have different detail shapes. A larger API can give both errors one documented problem-details contract.

With SQLite, the version check and mutation run in one SQL statement. The follow-up select on update happens inside that transaction before commit. `AUTOINCREMENT` avoids reusing committed IDs when rows are deleted. A real product may use stronger identity and credential management, audited key rotation, separate readiness checks, explicit migrations, and a database suitable for its workload. The capstone uses `create_all` as local bootstrap and provides a liveness route only.

### Run the service

In the directory containing `ticket_api.py`, generate two random keys and launch Uvicorn with the lab's interpreter. Keep this terminal open and use the interactive docs at `http://127.0.0.1:8000/docs`. Authorize with either key's value and try the routes. The environment variable is the raw key, without a `Bearer ` prefix.

**PowerShell**

```powershell
$env:TICKETS_ALPHA_KEY = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:TICKETS_BETA_KEY = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
.\.venv\Scripts\python.exe -m uvicorn ticket_api:app
```

**Bash**

```bash
export TICKETS_ALPHA_KEY="$(./.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export TICKETS_BETA_KEY="$(./.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"
./.venv/bin/python -m uvicorn ticket_api:app
```

To use a key in the interactive docs, inspect the local environment variable in the running shell before starting Uvicorn or pass it to an HTTP client from that shell. Treat keys as secrets even in development and avoid copying them into tickets, logs, or example data. `TICKETS_DATABASE_FILE` can specify a separate local file. Restart with the same file to see persisted rows. The process loads keys at startup, so newly generated local keys replace the previous ones when the process restarts.

**Manual trace.** Create `{"title":"Replace damaged keyboard"}`. Copy the ID and ETag from the 201. PATCH the ticket with `{"status":"closed"}` and that ETag in `If-Match`. Repeat the PATCH with the original ETag and observe 412. Then switch to the other team's key and GET the same ID to observe 404. Automated tests below exercise the same behavior without typing secrets or running a separate server.


### Test the API as a client

Save this as `test_ticket_api.py` and run `python -m pytest -q` with the capstone's environment. Pytest provides a fresh temporary database location for each test.

```python
import pytest
from fastapi.testclient import TestClient

from ticket_api import Settings, create_app

ALPHA_KEY = "a" * 43
BETA_KEY = "b" * 43
ALPHA = {"Authorization": f"Bearer {ALPHA_KEY}"}
BETA = {"Authorization": f"Bearer {BETA_KEY}"}


@pytest.fixture
def settings(tmp_path):
    return Settings(database_file=tmp_path / "test.db", alpha_key=ALPHA_KEY, beta_key=BETA_KEY)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def create(client, *, title="Replace keyboard", headers=ALPHA):
    response = client.post("/tickets", headers=headers, json={"title": title})
    assert response.status_code == 201
    return response


def test_invalid_credentials_receive_challenge(client):
    response = client.get("/tickets")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    invalid = client.get("/tickets", headers={"Authorization": "Bearer invalid"})
    assert invalid.status_code == 401


def test_create_and_persist_across_app_instances(settings):
    with TestClient(create_app(settings)) as first:
        created = create(first, title=" Replace keyboard ")
    path = created.headers["location"]
    assert created.headers["etag"] == '"1"'
    assert created.json()["title"] == "Replace keyboard"
    assert "team_id" not in created.json()
    with TestClient(create_app(settings)) as second:
        read = second.get(path, headers=ALPHA)
        assert read.status_code == 200
        assert read.json() == created.json()
        assert read.headers["etag"] == '"1"'


def test_team_cannot_read_list_patch_or_delete_other_team_ticket(client):
    alpha = create(client)
    beta = create(client, title="Beta-only ticket", headers=BETA)
    path = alpha.headers["location"]
    conditional_beta = {**BETA, "If-Match": alpha.headers["etag"]}

    assert client.get(path, headers=BETA).status_code == 404
    assert client.patch(path, headers=conditional_beta, json={"title": "Changed"}).status_code == 404
    assert client.delete(path, headers=conditional_beta).status_code == 404
    assert client.get(path, headers=ALPHA).json() == alpha.json()

    listed = client.get("/tickets", headers=BETA).json()["items"]
    assert [item["id"] for item in listed] == [beta.json()["id"]]


def test_preconditions_and_empty_delete_response(client):
    created = create(client)
    path = created.headers["location"]
    old = {**ALPHA, "If-Match": created.headers["etag"]}

    missing = client.patch(path, headers=ALPHA, json={"status": "closed"})
    assert missing.status_code == 428
    bad = client.patch(path, headers={**ALPHA, "If-Match": "1"}, json={"status": "closed"})
    assert bad.status_code == 400

    updated = client.patch(path, headers=old, json={"status": "closed"})
    assert updated.status_code == 200
    assert updated.json()["status"] == "closed"
    assert updated.json()["title"] == created.json()["title"]
    assert updated.headers["etag"] == '"2"'
    stale = client.patch(path, headers=old, json={"title": "Overwritten"})
    assert stale.status_code == 412
    assert client.delete(path, headers=old).status_code == 412

    deleted = client.delete(path, headers={**ALPHA, "If-Match": updated.headers["etag"]})
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert client.get(path, headers=ALPHA).status_code == 404


@pytest.mark.parametrize("patch", [{}, {"status": None}, {"team_id": "beta"}, {"status": "pending"}])
def test_rejected_patches_leave_record_unchanged(client, patch):
    created = create(client)
    path = created.headers["location"]
    response = client.patch(
        path, headers={**ALPHA, "If-Match": created.headers["etag"]}, json=patch
    )
    assert response.status_code == 422
    assert client.get(path, headers=ALPHA).json() == created.json()


def test_cursor_pages_include_only_this_team(client):
    first = create(client).json()["id"]
    create(client, headers=BETA)
    second = create(client).json()["id"]
    third = create(client).json()["id"]

    page1 = client.get("/tickets", headers=ALPHA, params={"limit": 2}).json()
    assert [item["id"] for item in page1["items"]] == [first, second]
    assert page1["next_after"] == second

    page2 = client.get(
        "/tickets", headers=ALPHA, params={"limit": 2, "after": page1["next_after"]}
    ).json()
    assert [item["id"] for item in page2["items"]] == [third]
    assert page2["next_after"] is None


def test_openapi_contains_security_and_preconditions(client):
    schema = client.get("/openapi.json").json()
    assert schema["components"]["securitySchemes"]["TeamBearerKey"]["scheme"] == "bearer"
    patch = schema["paths"]["/tickets/{ticket_id}"]["patch"]
    assert {"TeamBearerKey": []} in patch["security"]
    assert "401" in patch["responses"] and "412" in patch["responses"]
    assert "ETag" in patch["responses"]["200"]["headers"]
```

### What to extend next

- **Design a completed idempotent create.** Scope a client key to team and route, store it with a request fingerprint and result reference, and protect uniqueness in one transaction. Use the same result on matching retries and define the conflict result when the request differs.
- **Define consistent errors.** Add a problem-details handler and explicit tests for validation, 400, 401, 404, 412, 422, and 428. Preserve `WWW-Authenticate`. Make the OpenAPI schema reflect real outcomes.
- **Add a new status safely.** Design an additive migration, update the constraint, and check transition rules and existing clients. The current `create_all` cannot apply that change to an existing table.
- **Test a real database.** Port the model to your intended engine, add reviewed migrations, check indexes, and verify concurrent writes against actual transaction behavior.
- **Separate roles.** Add distinct read-only and write principals for the same team, preserve tenant scoping, and verify each action matrix entry through HTTP.

---

## 19. Exercises and answers

Try the questions without looking at the answers. When an exercise involves framework behavior, confirm it with a request or test.

### HTTP, validation, and architecture

1. You implement `POST /reports/analyze` to compute a result without storing a report. Which status is a natural success response? What changes if it queues a durable job?
2. The router declares `/users/{user_id}` with `user_id: int` above `/users/me`. Why could `GET /users/me` produce 422? How can you fix it?
3. Compare `name: str | None` and `name: str | None = None` in a Pydantic request model. How would you preserve omitted versus explicit null in a PATCH?
4. A response model excludes `password_hash`. A developer changes the function to return `JSONResponse(content=orm_dump)`. What must you verify?
5. A multipart API needs a file with a structured JSON metadata object. How can you define the request body so the client knows how to encode it?
6. Why should a service avoid commit in the cleanup of a default request-scoped yield dependency?

### Concurrency, storage, and security

7. A route declared `async def` calls a synchronous library and stutters under simultaneous requests. What change would you try and what would you measure?
8. Five replicas run two worker processes each. Each engine has pool size 8 and overflow 4. What is the worst-case application connection capacity?
9. Two clients read version 4 and both send updates. Explain the outcome when the database includes the version condition in the SQL update.
10. A JWT has a valid signature and unexpired `exp`. The `aud` claim names a different API. What should your API do?
11. A user from team B guesses the ID of a team A ticket. What should change in the database query and integration tests?
12. A browser can send a successful cross-origin patch but cannot read the ETag. Which response configuration is relevant?

### Reliability, tests, and deployment

13. A payment-like operation times out after committing. What properties let the client safely retry? How do you handle the same key with different input?
14. A pytest async test uses `ASGITransport` and gets “session factory missing”. Why and what should it do?
15. Your production deployment uses four workers and an in-process dict to store rate counts. Why do users appear to get a larger allowance?
16. A server sends the first half of a CSV export and then raises an error. Why might the response have status 200, and how should the client detect an incomplete result?
17. Clients depend on an enum and you want to add a value. Is that always compatible? What should you test?
18. You have 300 requests/s and each holds a DB connection for 30 ms on average. Estimate average connection demand. Why might a pool of exactly that size perform poorly?

### Answers

1. Return 200 with the computed result for an ordinary synchronous calculation. A durable job can return 202 with a job identifier and a status URL. The HTTP response acknowledges acceptance while work is pending.
2. The generic path matches the string “me”, and parameter validation then fails. Put the literal route first, choose distinct paths, or use a route convertor with appropriate matching behavior.
3. The first requires the field and permits null. The second permits omission. Use `model_dump(exclude_unset=True)` or inspect `model_fields_set`. Define explicit null behavior in the API and test it.
4. Returning a direct response bypasses model filtering. Serialize only explicitly approved fields, verify the raw response, and test that sensitive fields are absent. Returning the ordinary declared output model keeps FastAPI's filtering in the normal path.
5. Define a multipart contract with a file part and a text part containing JSON. Parse and validate the metadata explicitly with bounds, or make metadata and binary upload separate operations.
6. Cleanup can run after a success response has already been sent. If commit then fails, the client has received a false success. Commit the write before returning success and let cleanup close resources.
7. Use a sync endpoint for a sync stack, switch to the async version of the library, or offload one bounded blocking call. Measure event-loop lag, latency under concurrency, thread capacity, and upstream saturation.
8. $5\times2\times(8+4)=120$ possible connections for this service, plus migrations, operators, and other applications.
9. The first successful update matching 4 advances the record to 5 and commits. The other request's version predicate then matches zero rows. With an authorized still-existing record, return 412. Test this under your actual engine and isolation level.
10. Reject it. The signature authenticates the token under a key, but the intended recipient must also match your API's trusted audience configuration.
11. Fetch and mutate with a predicate containing both resource ID and the team derived from authenticated identity. Test item read, list, update, and delete with B's real credential, and verify A's row remains unchanged.
12. Expose `ETag` through `Access-Control-Expose-Headers` or the middleware's `expose_headers` configuration. Verify the browser received the header on the actual response.
13. Store a durable key and the committed outcome atomically with the mutation or use a carefully designed protocol. Return the stored result for the same intent and reject key reuse with a different request fingerprint according to the documented policy.
14. HTTPX's ASGI transport does not drive lifespan events on its own. Wrap the app in a lifespan manager or use a synchronous TestClient context for an appropriate test.
15. Each worker maintains independent counters. Traffic can consume the allowance on several workers. Coordinate through a shared limiter or enforce it at the gateway.
16. The status and headers were already sent before the exception. A client needs enough framing to detect truncation, such as a known byte count, integrity check, terminal marker, or a separately published completed artifact.
17. Some generated clients reject unknown enum values and consumer code may switch exhaustively. Check client behavior on new values, rollout order, OpenAPI compatibility, and how old clients handle the response.
18. $300\times0.030=9$ connections on average under stable conditions. Bursts, slow queries, uneven worker load, and connection waits raise the needed headroom. Match the total permitted connections to database capacity and test latency.

---


## Glossary

| Term | Meaning |
| --- | --- |
| **ASGI** | An event-driven Python interface between a protocol server and an application. |
| **API** | An interface clients use to invoke operations or exchange data under a contract. |
| **Authentication** | Verifying a caller or credential to establish identity. |
| **Authorization** | Deciding whether an authenticated or anonymous principal may perform an action on specific data. |
| **Backpressure** | A mechanism that prevents a producer from overwhelming a consumer. |
| **Bearer credential** | A credential usable by a party that possesses it, subject to validation and policy. |
| **Connection pool** | Reusable database or HTTP connections with bounded allocation. |
| **CORS** | Browser rules for cross-origin requests and access to their responses. |
| **CSRF** | A site causes a browser to make an unintended request using ambient credentials. |
| **Cursor** | A position or opaque continuation token used to retrieve another page. |
| **Dependency** | A reusable callable invoked by FastAPI to supply a value or enforce a requirement. |
| **ETag** | An HTTP validator identifying a selected representation version. |
| **Idempotency** | Repeating an operation has the same intended effect as performing it once, under its contract. |
| **Isolation level** | Database rules for what concurrent transactions can observe or affect. |
| **JWT** | A compact claims format used in signed or encrypted token designs. |
| **Lifespan** | Application-level startup and shutdown handling per process or running app instance. |
| **Liveness** | Whether a process can continue to make basic progress. |
| **Middleware** | Code surrounding the application at the request/response boundary. |
| **Migration** | A recorded versioned change to database structure or data. |
| **Multipart** | A request representation split into named parts, such as file and form fields. |
| **N+1 query** | A list query followed by a separate additional query for each item. |
| **OIDC** | OpenID Connect, an identity layer on top of OAuth 2.0. |
| **OpenAPI** | A machine-readable specification format for HTTP APIs. |
| **Optimistic concurrency** | Allow concurrent work, then atomically verify an expected version before writing. |
| **ORM** | Object-relational mapping, connecting language-level objects to relational tables and queries. |
| **Path operation** | A FastAPI route for a specific HTTP method and path. |
| **Principal** | The authenticated identity or service on whose behalf an operation runs. |
| **Readiness** | Whether an instance should receive traffic now. |
| **Schema** | A description of a data shape and its constraints. |
| **Serialization** | Converting internal data to a representation clients or systems can consume. |
| **Session** | In SQLAlchemy, an object managing persistence state and transactions. In browser auth, a tracked login state. |
| **SLA, SLI, SLO** | A service agreement, a measured service indicator, and a target for that indicator. |
| **SSE** | Server-sent events, a text event stream from server to client over HTTP. |
| **Tenant** | A scope whose resources should be isolated from other customers or groups. |
| **Transaction** | A bounded unit of database work that commits or rolls back under specified guarantees. |
| **Validation** | Checking and potentially normalizing data according to declared rules. |
| **WebSocket** | A bidirectional message protocol with a long-lived connection. |
| **Worker** | A process serving application requests or consuming background jobs, depending on context. |

---

## Production checklist

| Area | Evidence before release |
| --- | --- |
| **Contract** | Paths, methods, status codes, media types, validation errors, pagination, sample payloads, and compatibility policy are documented and exercised. |
| **Identity and access** | Authentication checks trusted credential properties. Read, list, export, and write access are scoped to the actual resource. Negative cases leave data unchanged. |
| **Secrets and observability** | Secrets stay out of source, client-visible errors, and ordinary logs. A correlated trace can explain common failures without exposing sensitive bodies. |
| **Persistence** | Transactions commit before HTTP write success. Constraints protect invariants. Concurrent updates and retry ambiguity have defined outcomes. |
| **Migrations** | Reviewed migrations have been tried with realistic data, and overlapping application versions work through the rollout. |
| **Performance** | Representative load fits required latency and saturation targets. Connection and worker limits reflect database and machine capacity. |
| **Failure handling** | Timeouts, retries, partial failures, shutdown, dependency outages, and job deduplication are tested under the intended execution model. |
| **Proxy and browser** | TLS, trusted proxy headers, allowed hosts, CORS, CSRF, and streaming behavior match the actual deploy path and clients. |
| **Release** | Dependencies and image are reproducible, readiness and liveness are meaningful, and canary and rollback steps are defined. |

### Choose the first diagnostic step

| Situation | First action |
| --- | --- |
| Unexpected 422 | Inspect error locations and compare the serialized request with the OpenAPI input shape. |
| Incorrect or missing auth | Inspect server-side credential validation, scope, and challenge with a known test principal. |
| Lost update | Follow the full write trace and confirm the DB predicate includes the expected version. |
| Timeout | Separate client, proxy, server queue, DB pool, query, and upstream time. |
| Latency under load | Measure tail latencies and pool and thread saturation while reproducing representative traffic. |
| Need confidence in a feature | Add a test through the client-visible entry point, then assert the result and its side effects. |

---

## Primary references

1. **Protocols and contracts.** [HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110.html) · [HTTP Caching](https://www.rfc-editor.org/rfc/rfc9111.html) · [Problem Details](https://www.rfc-editor.org/rfc/rfc9457.html) · [OpenAPI](https://spec.openapis.org/oas/latest.html) · [ASGI](https://asgi.readthedocs.io/en/latest/specs/main.html)
2. **API construction.** [FastAPI tutorial](https://fastapi.tiangolo.com/tutorial/) · [Responses](https://fastapi.tiangolo.com/tutorial/response-model/) · [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/) · [Lifespan](https://fastapi.tiangolo.com/advanced/events/) · [Starlette routing](https://www.starlette.dev/routing/)
3. **Validation and persistence.** [Pydantic models](https://docs.pydantic.dev/latest/concepts/models/) · [Pydantic serialization](https://docs.pydantic.dev/latest/concepts/serialization/) · [SQLAlchemy 2.0 sessions](https://docs.sqlalchemy.org/en/20/orm/session_basics.html) · [Alembic tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html)
4. **Security.** [OAuth 2.0 Security BCP](https://www.rfc-editor.org/rfc/rfc9700.html) · [OpenID Connect Core](https://openid.net/specs/openid-connect-core-1_0.html) · [PyJWT](https://pyjwt.readthedocs.io/en/stable/api.html) · [OWASP Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)
5. **Testing and operations.** [FastAPI testing](https://fastapi.tiangolo.com/tutorial/testing/) · [HTTPX transports](https://www.python-httpx.org/advanced/transports/) · [FastAPI behind a proxy](https://fastapi.tiangolo.com/advanced/behind-a-proxy/) · [Uvicorn deployment](https://www.uvicorn.org/deployment/) · [OpenTelemetry Python](https://opentelemetry.io/docs/languages/python/)
