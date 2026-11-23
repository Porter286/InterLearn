# InterLearn

*A Course-Centred Knowledge and Collaborative Learning Platform*

InterLearn is a database design coursework prototype. Learning platforms commonly organise access around courses, activities and files. InterLearn makes the course topic a first-class record, linking concepts across courses to versioned resources, passage-level discussion and teacher review.

## Features

- **Course-centred knowledge network.** Browse topics by course and teaching week. The React Flow Knowledge Explorer shows typed prerequisite, part-of and related-to edges, including links to topics owned by another course.
- **Versioned resources and contextual Q&A.** Read hosted PDFs, attach a question or annotation to a page or selection, and reopen the original resource version from a discussion. Recommendations can move to a new version while older anchors retain their context.
- **Student proposals and teacher approval.** Members propose changes for review. A cross-course relationship requires approval in each affected course scope before publication.
- **Topic history and course-scoped permissions.** Topic edits create revision records. Course membership governs access to collaboration and determines who can moderate or approve changes.

## Architecture

**React + TypeScript + Vite → FastAPI → SQLAlchemy → PostgreSQL**

The front end uses React Flow for the graph and PDF.js for reading and annotations. Vite proxies `/api` to FastAPI in development. The API uses SQLAlchemy ORM for entity operations and parameterised SQL for selected graph and reporting queries. Alembic manages schema changes. PostgreSQL stores resource versions, hashes, storage keys and anchor metadata. The matching hosted PDF bytes live in the local storage directory.

## Database design

| Mechanism | Application |
| --- | --- |
| Composite foreign keys | Bind recommendations to the topic's course and the selected resource version. Questions and anchors retain their association and version context. |
| CHECK and UNIQUE constraints | Limit relationship shape and type, canonicalise symmetric pairs and enforce one review per proposal and course scope. |
| PostgreSQL triggers | Capture topic revisions, protect history, and reject directed cycles. A per-type guard row serialises competing directed relationship changes. |
| Recursive CTE | Traverses incoming prerequisite edges with a bounded depth and returns topic and edge paths. |
| Transactional publication | The review route locks the proposal, checks its revision snapshot and publishes only after every affected course has approved. Final approval and publication commit together. |
| Resource versioning | New versions receive new rows. Questions and annotations continue to reference the original version. |

Detailed schema, design trade-offs and implementation links are in [DATABASE_DESIGN.md](DATABASE_DESIGN.md). Product scope is in [PROJECT_SPEC.md](PROJECT_SPEC.md).

## Screenshots

Frames from the running coursework prototype, cropped to the application viewport. The people and teaching material shown are demo fixtures.

| Dashboard | Knowledge Explorer |
| --- | --- |
| ![Course cards for Applied Machine Learning and Database Development and Design](docs/screenshots/dashboard.png) | ![SQL JOIN and its links to Applied Machine Learning topics](docs/screenshots/knowledge-explorer.png) |

| PDF reader | Teacher Workspace |
| --- | --- |
| ![PDF selection, anchored question and annotations](docs/screenshots/pdf-reader.png) | ![Approved relationship proposal with decisions from both course scopes](docs/screenshots/teacher-workspace.png) |

## Local setup

### 1. Prerequisites and database

Use PostgreSQL 17 with `psql` and `pg_restore`, Python 3.12, and Node.js 20.19 or later on the 20.x line, or 22.12 or later. The coursework snapshot was exported with PostgreSQL 17.12. The commands below use PowerShell from the repository root and a local PostgreSQL service on port 55432.

Connect as an administrator using `psql -h 127.0.0.1 -p 55432 -U postgres -d postgres`. In `psql`, create a dedicated role and a fresh, empty database for InterLearn.

```sql
CREATE ROLE interlearn LOGIN;
\password interlearn
CREATE DATABASE interlearn OWNER interlearn;
```

For the optional [Docker Compose setup](compose.yaml), set a local `POSTGRES_PASSWORD` and `POSTGRES_PORT=55432` before running `docker compose up -d --wait db`. Compose creates the role and database in a fresh volume. [.env.example](.env.example) lists example environment values. The native setup sets its variables in PowerShell.

### 2. Restore the demo or migrate an empty schema

Use a new, empty database. The repository retains the H3 demo dump, matching fictional PDF and sample SQL JOIN video under their original relative paths. The restore script checks file hashes, rejects a nonempty target and checks the restored Alembic revision.

```powershell
$credential = Get-Credential -UserName interlearn -Message 'Local PostgreSQL password'
$env:PGPASSWORD = $credential.GetNetworkCredential().Password
try {
    .\database\restore.ps1 -Database interlearn -DbUser interlearn -Port 55432
    $dbPassword = [Uri]::EscapeDataString($env:PGPASSWORD)
    $env:DATABASE_URL = "postgresql+psycopg://interlearn:$($dbPassword)@127.0.0.1:55432/interlearn"
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    Remove-Variable credential, dbPassword -ErrorAction SilentlyContinue
}
$env:INTERLEARN_FILE_STORAGE = (Resolve-Path .\storage).Path

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
Push-Location frontend
npm.cmd ci
Pop-Location
```

For a fresh schema instead, skip the restore call above, configure the same environment and dependencies, and run the following from the repository root. The seed creates baseline fixtures. The historical PDF, discussion and approval records shown in the screenshots come from the H3 restore.

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m app.seed
..\.venv\Scripts\python.exe -m app.seed_collaboration
..\.venv\Scripts\python.exe -m app.demo_auth maya@interlearn.example --generate
Pop-Location
```

Repeat the final command for each account needed when using the seed path. It writes the newly generated local demo password to your terminal.

### 3. Run the application

In the PowerShell session configured above, launch the API from the repository root.

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

From a second PowerShell session opened at the repository root, launch Vite.

```powershell
Set-Location frontend
npm.cmd run dev
```

Open the [dashboard](http://127.0.0.1:5173/dashboard). Keep Vite on port 5173 for the URL embedded in the H3 sample video record. Use the [health route](http://127.0.0.1:8000/api/health) to check API database connectivity.

### Demo walkthrough

The H3 snapshot contains four fictional local accounts with the shared demo password `123456`. The password applies only to this local demo.

| Account | SOE206TC | AIP202TC |
| --- | --- | --- |
| `maya@interlearn.example` | Student | Student |
| `alex@interlearn.example` | Student | Student |
| `lin@interlearn.example` | Teacher | Student |
| `chen@interlearn.example` | — | Teacher |

Browse **SOE206TC → Knowledge Explorer → SQL JOIN** and follow a cross-course edge. Sign in as Maya to open the linked question and return to its original hosted PDF page. In Lin's **Teacher Workspace**, open the approved relationship in the review queue to see both course decisions.

## Testing

The final coursework H3 record reports **68 passing PostgreSQL integration tests** on 22 November 2026 and passing TypeScript and Vite checks. These are historical results. The test suite covers migrations, relational constraints, graph cycles, course permissions, concurrent reviews and historical PDF links.

Install the development dependencies above. Create a separate PostgreSQL database owned by the local `interlearn` role and set `TEST_DATABASE_URL` to that URL before running the tests. The suite creates and drops disposable schemas in that database.

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -m pytest -q
Pop-Location

Push-Location frontend
npm.cmd run build
Pop-Location
```

## Project status

InterLearn was developed for a university Database Development and Design coursework. The prototype focuses on course knowledge organisation, versioned learning resources and collaborative review. It runs locally with simulated data and is independent of institutional teaching systems.

Future work includes optimistic concurrency for direct edits, OCR for scanned PDFs, graph-query profiling at larger scales and usability studies with students and teachers.
