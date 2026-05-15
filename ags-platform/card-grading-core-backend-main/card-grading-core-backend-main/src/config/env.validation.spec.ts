import { validateEnv } from './env.validation';

describe('validateEnv', () => {
  it('accepts a valid development configuration', () => {
    const out = validateEnv({
      DATABASE_URL: 'postgresql://localhost:5432/test',
      DIRECT_URL: 'postgresql://localhost:5432/test',
      NODE_ENV: 'development',
      JWT_SECRET: 'change-me-in-env',
    });
    expect(out.DATABASE_URL).toBeDefined();
  });

  it('rejects weak JWT in production', () => {
    expect(() =>
      validateEnv({
        DATABASE_URL: 'postgresql://localhost:5432/test',
        NODE_ENV: 'production',
        JWT_SECRET: 'change-me-in-production',
      }),
    ).toThrow(/JWT_SECRET/);
  });
});
