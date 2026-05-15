/**
 * Fail fast on invalid or unsafe configuration (especially in production).
 */
export function validateEnv(config: Record<string, unknown>): Record<string, unknown> {
  if (config.DATABASE_URL && !config.DIRECT_URL) {
    config.DIRECT_URL = config.DATABASE_URL;
    process.env.DIRECT_URL = String(config.DATABASE_URL);
  }

  const errors: string[] = [];

  if (!config.DATABASE_URL || String(config.DATABASE_URL).trim() === '') {
    errors.push('DATABASE_URL is required');
  }

  const nodeEnv = String(config.NODE_ENV ?? 'development');
  const jwtSecret = String(config.JWT_SECRET ?? '');

  const weakJwt = new Set(['', 'change-me-in-env', 'change-me-in-production', 'changeme']);
  if (nodeEnv === 'production' && weakJwt.has(jwtSecret)) {
    errors.push('JWT_SECRET must be set to a strong, non-default value when NODE_ENV=production');
  }

  const driver = String(config.STORAGE_DRIVER ?? 's3').toLowerCase();
  if (driver === 'azure') {
    if (!config.AZURE_STORAGE_ACCOUNT || String(config.AZURE_STORAGE_ACCOUNT).trim() === '') {
      errors.push('AZURE_STORAGE_ACCOUNT is required when STORAGE_DRIVER=azure');
    }
    if (!config.AZURE_STORAGE_KEY || String(config.AZURE_STORAGE_KEY).trim() === '') {
      errors.push('AZURE_STORAGE_KEY is required when STORAGE_DRIVER=azure');
    }
    if (!config.AZURE_STORAGE_CONTAINER || String(config.AZURE_STORAGE_CONTAINER).trim() === '') {
      errors.push('AZURE_STORAGE_CONTAINER is required when STORAGE_DRIVER=azure');
    }
  }

  const webhook = String(config.GRADING_WEBHOOK_SECRET ?? '');
  if (nodeEnv === 'production' && webhook.length > 0 && webhook.length < 24) {
    errors.push('GRADING_WEBHOOK_SECRET should be at least 24 characters in production');
  }

  if (errors.length) {
    throw new Error(`Invalid environment configuration:\n  - ${errors.join('\n  - ')}`);
  }

  return config;
}
