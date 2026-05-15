/**
 * Runs before e2e tests load AppModule — avoids BullMQ / Redis connections during Jest.
 */
process.env.DISABLE_BULLMQ = 'true';
