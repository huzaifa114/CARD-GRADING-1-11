import { Logger, ValidationPipe } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { NestFactory } from '@nestjs/core';
import { DocumentBuilder, SwaggerModule } from '@nestjs/swagger';
import compression from 'compression';
import helmet from 'helmet';
import { AppModule } from './app.module';

async function bootstrap() {
  const app = await NestFactory.create(AppModule, {
    bufferLogs: false,
  });

  const configService = app.get(ConfigService);
  const port = configService.get<number>('app.port') ?? 3000;
  const frontendUrl = configService.get<string>('app.frontendUrl') ?? '*';
  const nodeEnv = configService.get<string>('app.nodeEnv') ?? 'development';

  app.use(
    helmet({
      crossOriginEmbedderPolicy: false,
      // API serves JSON + Swagger static assets; CSP is disabled to avoid breaking /api/docs in all environments.
      contentSecurityPolicy: false,
    }),
  );
  app.use(compression());

  app.enableCors({
    origin: frontendUrl === '*' ? true : [frontendUrl],
    credentials: true,
  });

  app.setGlobalPrefix('api', { exclude: ['health'] });

  app.useGlobalPipes(
    new ValidationPipe({
      whitelist: true,
      forbidNonWhitelisted: true,
      transform: true,
      transformOptions: { enableImplicitConversion: true },
    }),
  );

  const swaggerConfig = new DocumentBuilder()
    .setTitle('AI-Based Card Grading API')
    .setDescription(
      'NestJS application backend for the AI-Based Card Grading System. ' +
        'Image processing, OpenCV, YOLO, defect detection, heatmaps and the grading algorithm ' +
        'are handled by a separate Python service. This API covers auth, users, dealers, clients, ' +
        'orders, cards, grading jobs, reports, dashboard, and integration placeholders.',
    )
    .setVersion('1.0.0')
    .addBearerAuth({
      type: 'http',
      scheme: 'bearer',
      bearerFormat: 'JWT',
      in: 'header',
    })
    .build();

  const document = SwaggerModule.createDocument(app, swaggerConfig);
  SwaggerModule.setup('api/docs', app, document, {
    swaggerOptions: { persistAuthorization: true },
  });

  await app.listen(port);

  const logger = new Logger('Bootstrap');
  logger.log(`Environment: ${nodeEnv}`);
  logger.log(`Server running at: http://localhost:${port}`);
  logger.log(`Swagger docs:    http://localhost:${port}/api/docs`);
  logger.log(`Health check:    http://localhost:${port}/health`);
}

bootstrap().catch((err) => {
  // eslint-disable-next-line no-console
  console.error('Failed to start application', err);
  process.exit(1);
});
