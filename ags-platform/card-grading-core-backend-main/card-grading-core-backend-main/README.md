# Card Grading Backend (NestJS)

The application backend for the **AI-Based Card Grading System**.

> Image processing, AI, OpenCV, YOLO, the grading algorithm, heatmaps, and defect
> detection live in a **separate Python service** (in `../backend`). This
> NestJS service is responsible only for: authentication, users, dealers,
> clients, orders, cards, CRM workflow, file metadata, report metadata,
> dashboard APIs, Swagger docs, the database, and the integration *placeholder*
> that will eventually call the Python grading service.

## Tech stack

- **NestJS 10** + **TypeScript 5**
- **PostgreSQL** + **Prisma ORM**
- **JWT** authentication (`@nestjs/jwt`, `passport-jwt`) + **bcrypt**
- Role-based access control (RBAC) via custom `@Roles()` + `RolesGuard`
- **Swagger / OpenAPI** at `/api/docs`
- **class-validator** + **class-transformer** with a global `ValidationPipe`
- **Helmet**, **CORS**, **compression**
- Docker / Docker Compose support
- Redis-friendly env placeholders for the future BullMQ grading queue

## Project structure

```
src/
  main.ts                # bootstrap: Helmet, CORS, ValidationPipe, Swagger
  app.module.ts          # wires every feature module + global guards/filters
  app.controller.ts      # /health endpoint

  common/
    decorators/          # @CurrentUser, @Roles, @Public
    guards/              # JwtAuthGuard, RolesGuard
    enums/               # UserRole, OrderStatus, CardStatus, GradingJobStatus
    filters/             # AllExceptionsFilter
    interceptors/        # TransformInterceptor (uniform response envelope)
    utils/               # generateOrderNumber, ...

  config/
    app.config.ts        # typed `app.*` namespace for ConfigService

  prisma/
    prisma.module.ts     # @Global() PrismaModule
    prisma.service.ts    # extends PrismaClient + connection lifecycle

  auth/                  # /auth/register, /auth/login, /auth/me
  users/                 # CRUD (ADMIN/STAFF)
  dealers/               # CRUD
  clients/               # CRUD
  orders/                # CRUD + GET /orders/:id/cards
  cards/                 # CRUD + PATCH :id/status + GET :id/grading-result
  grading-jobs/          # POST + GET :id + PATCH :id/status (calls Python placeholder)
  reports/               # GET /reports/card/:cardId
  dashboard/             # GET /dashboard/stats
  audit-logs/            # AuditLogsService (used internally)

  integrations/
    python-grading/      # placeholder service for the Python grading API
    card-dealer-pro/     # placeholder service for the Card Dealer Pro integration

prisma/
  schema.prisma          # all models + enums
  seed.ts                # creates a default admin user
```

### Architecture explanation

- **Modular NestJS design**. Every domain (auth, users, dealers, clients,
  orders, cards, grading-jobs, reports, dashboard) is its own self-contained
  module with controller + service + DTOs.
- **Prisma is the single source of truth**. All persistence goes through
  `PrismaService`. The Prisma schema models the CRM workflow (Dealer → Order →
  Card → GradingJob → Report) plus auth (User) and an AuditLog.
- **Auth is global**. `JwtAuthGuard` is registered as an `APP_GUARD`, so every
  route is protected by default. Use `@Public()` to opt out (used by
  `/auth/login`, `/auth/register`, `/health`, `/api/docs`).
- **RBAC is opt-in per route**. `RolesGuard` is also global; it only enforces
  when a controller/handler is decorated with `@Roles(UserRole.ADMIN, ...)`.
- **Validation is global**. `ValidationPipe` runs on every request with
  `whitelist`, `forbidNonWhitelisted`, and DTO transformation enabled.
- **Uniform responses**. `TransformInterceptor` wraps every successful
  response as `{ success, data, timestamp }`. `AllExceptionsFilter` produces a
  consistent error shape.
- **Python service boundary**. `GradingJobsService.create()` calls the
  placeholder `PythonGradingService.submitJob()`. Replace that body with a
  real HTTP call when the Python API is ready — no other changes required.

## Setup

### 1. Prerequisites

- Node.js **20+**
- npm (or pnpm / yarn — adjust commands accordingly)
- PostgreSQL 14+ running locally, **or** use Docker Compose (below)

### 2. Install dependencies

```bash
cd nestjs-backend
npm install
```

### 3. Configure environment

```bash
cp .env.example .env
# then edit .env and at minimum set:
#   DATABASE_URL
#   JWT_SECRET
```

`.env` variables:

| Variable | Description |
| --- | --- |
| `NODE_ENV` | `development` / `production` / `test` |
| `PORT` | HTTP port (default `3000`) |
| `FRONTEND_URL` | CORS allow-origin for the frontend |
| `DATABASE_URL` | PostgreSQL connection string used by Prisma at runtime (use the **pooled** URL on Neon) |
| `DIRECT_URL` | Optional direct (non-pooler) URL Prisma uses for `migrate` / `db push`. Required on Neon, leave blank for local Postgres. |
| `JWT_SECRET` | Secret used to sign JWTs (use a long random value) |
| `JWT_EXPIRES_IN` | e.g. `7d`, `1h`, `15m` |
| `PYTHON_GRADING_URL` | Base URL of the Python grading worker (internal / private network; not end-user JWT auth) |
| `REDIS_HOST` / `REDIS_PORT` | Redis for BullMQ when `USE_GRADING_QUEUE=true` |
| `CARD_DEALER_PRO_BASE_URL` / `CARD_DEALER_PRO_API_KEY` | Placeholder integration |
| `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` / `SEED_ADMIN_NAME` | Used by `prisma:seed` |

#### Using Neon (or any pooled Postgres)

Neon gives you two host names — a pooled one (`...-pooler...`) and a direct one
(without `-pooler`). Set them like this in `.env`:

```env
DATABASE_URL="postgresql://USER:PASS@ep-xxxxx-pooler.region.aws.neon.tech/db?sslmode=require&channel_binding=require&pgbouncer=true&connection_limit=1"
DIRECT_URL="postgresql://USER:PASS@ep-xxxxx.region.aws.neon.tech/db?sslmode=require&channel_binding=require"
```

The schema (`prisma/schema.prisma`) wires both:

- `url`        → `DATABASE_URL` (used by the running app, via the pooler)
- `directUrl`  → `DIRECT_URL`  (used by `prisma migrate` / `prisma db push`)

The `pgbouncer=true&connection_limit=1` query params are required for Prisma
to play nice with PgBouncer's transaction-pool mode.

### 4. Database

Generate the Prisma client and run the initial migration:

```bash
npm run prisma:generate
npm run prisma:migrate -- --name init
```

Seed an admin user:

```bash
npm run prisma:seed
```

By default this creates:

- **email:** `admin@cardgrading.local`
- **password:** `Admin@12345`

> Change these in `.env` (`SEED_ADMIN_*`) before seeding production.

### 5. Run the project

```bash
# development (watch mode)
npm run start:dev

# production
npm run build
npm run start:prod
```

You should see logs ending with:

```
[Bootstrap] Server running at: http://localhost:3000
[Bootstrap] Swagger docs:    http://localhost:3000/api/docs
[Bootstrap] Health check:    http://localhost:3000/health
```

### 6. Swagger

Open: **http://localhost:3000/api/docs**

Click **Authorize** in the Swagger UI, paste a JWT obtained from
`POST /api/auth/login`, and you can call every protected endpoint.

## Docker

Bring up Postgres + Redis + the API in one command:

```bash
docker compose up --build
```

The API will be available at `http://localhost:3000`. The container runs
`prisma migrate deploy` automatically before starting.

## API quick reference

All routes are prefixed with `/api` (except `/health`). Examples below omit
the prefix for brevity.

### Auth (`/auth`)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| POST | `/auth/register` | public | Register a new CLIENT account |
| POST | `/auth/login` | public | Returns `{ accessToken, user }` |
| GET  | `/auth/me` | bearer | Currently authenticated user |

### Users (`/users`) — ADMIN / STAFF

`GET /`, `GET /:id`, `POST /`, `PATCH /:id`, `DELETE /:id`

### Dealers (`/dealers`) and Clients (`/clients`)

Standard CRUD with role checks (see controllers for exact roles).

### Orders (`/orders`)

`GET /`, `GET /:id`, `POST /`, `PATCH /:id`, `DELETE /:id`,
`GET /:id/cards`

### Cards (`/cards`)

`GET /`, `GET /:id`, `POST /`, `PATCH /:id`, `DELETE /:id`,
`PATCH /:id/status`, `GET /:id/grading-result`

### Grading Jobs (`/grading-jobs`)

`POST /` (submits to the Python service placeholder),
`GET /:id`, `PATCH /:id/status`

### Reports (`/reports`)

`GET /reports/card/:cardId`

### Dashboard (`/dashboard`) — ADMIN / STAFF

`GET /dashboard/stats` returns:

```json
{
  "totalOrders": 0,
  "pendingOrders": 0,
  "processingOrders": 0,
  "completedOrders": 0,
  "totalCards": 0,
  "gradedCards": 0,
  "failedCards": 0
}
```

## Testing

```bash
npm test              # unit
npm run test:e2e      # e2e (configure test/jest-e2e.json as needed)
```

## Useful scripts

| Script | Description |
| --- | --- |
| `npm run start:dev` | Start Nest in watch mode |
| `npm run build` | Compile TypeScript to `dist/` |
| `npm run start:prod` | Run the compiled app |
| `npm run lint` | ESLint with Prettier |
| `npm run format` | Prettier write |
| `npm run prisma:generate` | Generate the Prisma client |
| `npm run prisma:migrate` | Run a dev migration |
| `npm run prisma:migrate:deploy` | Run pending migrations in prod |
| `npm run prisma:studio` | Open Prisma Studio |
| `npm run prisma:seed` | Seed a default admin user |

## What lives where

| Concern | Location |
| --- | --- |
| OpenAPI / Swagger setup | `src/main.ts` |
| Global guards (Jwt + Roles) | `src/app.module.ts` (`APP_GUARD`) |
| Global response envelope | `src/common/interceptors/transform.interceptor.ts` |
| Global error formatting | `src/common/filters/all-exceptions.filter.ts` |
| Public route opt-out | `@Public()` (`src/common/decorators/public.decorator.ts`) |
| Role enforcement | `@Roles(UserRole.X)` |
| Current user injection | `@CurrentUser('userId')` |
| Python integration | `src/integrations/python-grading/python-grading.service.ts` |
| Card Dealer Pro integration | `src/integrations/card-dealer-pro/card-dealer-pro.service.ts` |
# card-grading-core-backend
