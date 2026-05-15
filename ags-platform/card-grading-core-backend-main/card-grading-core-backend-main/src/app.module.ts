import { BullModule } from '@nestjs/bullmq';
import { Module } from '@nestjs/common';
import { ConfigModule, ConfigService } from '@nestjs/config';
import { APP_FILTER, APP_GUARD, APP_INTERCEPTOR } from '@nestjs/core';
import { ThrottlerGuard, ThrottlerModule } from '@nestjs/throttler';
import { AppController } from './app.controller';
import { AuditLogsModule } from './audit-logs/audit-logs.module';
import { AuthModule } from './auth/auth.module';
import { CardsModule } from './cards/cards.module';
import { ClientsModule } from './clients/clients.module';
import { AllExceptionsFilter } from './common/filters/all-exceptions.filter';
import { JwtAuthGuard } from './common/guards/jwt-auth.guard';
import { RolesGuard } from './common/guards/roles.guard';
import { TransformInterceptor } from './common/interceptors/transform.interceptor';
import appConfig from './config/app.config';
import { validateEnv } from './config/env.validation';
import { DashboardModule } from './dashboard/dashboard.module';
import { DealersModule } from './dealers/dealers.module';
import { GradingJobsModule } from './grading-jobs/grading-jobs.module';
import { GradingWebhookModule } from './webhooks/grading-webhook.module';
import { CardDealerProModule } from './integrations/card-dealer-pro/card-dealer-pro.module';
import { PythonGradingModule } from './integrations/python-grading/python-grading.module';
import { OrdersModule } from './orders/orders.module';
import { OrganizationsModule } from './organizations/organizations.module';
import { PrismaModule } from './prisma/prisma.module';
import { ReportsModule } from './reports/reports.module';
import { StorageModule } from './storage/storage.module';
import { UsersModule } from './users/users.module';

const disableBull = process.env.DISABLE_BULLMQ === 'true';

@Module({
  imports: [
    ConfigModule.forRoot({
      isGlobal: true,
      load: [appConfig],
      envFilePath: ['.env'],
      validate: validateEnv,
    }),

    ThrottlerModule.forRoot([
      {
        name: 'global',
        ttl: 60_000,
        limit: 400,
      },
    ]),

    PrismaModule,
    AuditLogsModule,

    ...(disableBull
      ? []
      : [
          BullModule.forRootAsync({
            imports: [ConfigModule],
            inject: [ConfigService],
            useFactory: (cfg: ConfigService) => ({
              connection: {
                host: cfg.get<string>('app.redis.host') ?? 'localhost',
                port: Number(cfg.get<number>('app.redis.port') ?? 6379),
                lazyConnect: true,
                maxRetriesPerRequest: null,
              },
            }),
          }),
        ]),

    StorageModule,
    OrganizationsModule,

    AuthModule,
    UsersModule,
    DealersModule,
    ClientsModule,
    OrdersModule,
    CardsModule,
    GradingJobsModule,
    GradingWebhookModule,
    ReportsModule,
    DashboardModule,

    PythonGradingModule,
    CardDealerProModule,
  ],
  controllers: [AppController],
  providers: [
    { provide: APP_GUARD, useClass: JwtAuthGuard },
    { provide: APP_GUARD, useClass: RolesGuard },
    { provide: APP_GUARD, useClass: ThrottlerGuard },
    { provide: APP_INTERCEPTOR, useClass: TransformInterceptor },
    { provide: APP_FILTER, useClass: AllExceptionsFilter },
  ],
})
export class AppModule {}
