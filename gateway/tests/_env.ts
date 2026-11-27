// Imported FIRST by every test file: keep pino quiet and avoid the pino-pretty worker thread.
process.env.NODE_ENV = 'production';
process.env.LOG_LEVEL = 'silent';
delete process.env.AI_WORKER_URL;
export {};
