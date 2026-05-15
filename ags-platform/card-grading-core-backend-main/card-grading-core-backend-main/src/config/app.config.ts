import { registerAs } from '@nestjs/config';

export default registerAs('app', () => ({
  nodeEnv: process.env.NODE_ENV ?? 'development',
  port: parseInt(process.env.PORT ?? '3000', 10),
  frontendUrl: process.env.FRONTEND_URL ?? 'http://localhost:3001',

  /** Default tenant for self-serve registration and seeds. */
  defaultOrganizationId:
    process.env.DEFAULT_ORGANIZATION_ID ?? '00000000-0000-4000-8000-000000000001',

  jwt: {
    secret: process.env.JWT_SECRET ?? 'change-me-in-env',
    expiresIn: process.env.JWT_EXPIRES_IN ?? '7d',
  },

  database: {
    url: process.env.DATABASE_URL,
  },

  pythonGrading: {
    url: process.env.PYTHON_GRADING_URL ?? 'http://localhost:8000',
  },

  /** Base URL the Python worker uses to POST grading callbacks (use http://api:3000 in Docker Compose). */
  publicApiUrl: process.env.PUBLIC_API_URL ?? 'http://localhost:3000',

  /** Shared secret for POST /api/webhooks/grading/complete (must match grading-python GRADING_CALLBACK_SECRET). */
  gradingWebhookSecret: process.env.GRADING_WEBHOOK_SECRET ?? '',

  redis: {
    host: process.env.REDIS_HOST ?? 'localhost',
    port: parseInt(process.env.REDIS_PORT ?? '6379', 10),
  },

  gradingQueue: {
    /** When true, grading dispatch runs in BullMQ instead of inline with the HTTP request. */
    enabled: process.env.USE_GRADING_QUEUE === 'true',
  },

  /** s3 (default) | azure — private scan storage for presigned URLs */
  storage: {
    driver: (process.env.STORAGE_DRIVER ?? 's3').toLowerCase(),
  },

  azureStorage: {
    account: process.env.AZURE_STORAGE_ACCOUNT ?? '',
    accountKey: process.env.AZURE_STORAGE_KEY ?? '',
    container: process.env.AZURE_STORAGE_CONTAINER ?? '',
  },

  s3: {
    region: process.env.S3_REGION ?? process.env.AWS_REGION ?? '',
    bucket: process.env.S3_BUCKET ?? '',
    /** Optional custom endpoint (MinIO, R2, etc.). */
    endpoint: process.env.S3_ENDPOINT ?? '',
    /** Default TTL for presigned URLs (seconds). */
    presignExpiresSeconds: parseInt(process.env.S3_PRESIGN_EXPIRES_SECONDS ?? '900', 10),
  },

  cardDealerPro: {
    baseUrl: process.env.CARD_DEALER_PRO_BASE_URL ?? '',
    apiKey: process.env.CARD_DEALER_PRO_API_KEY ?? '',
  },
}));
