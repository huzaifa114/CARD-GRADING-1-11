import {
  ArgumentsHost,
  Catch,
  ExceptionFilter,
  HttpException,
  HttpStatus,
  Logger,
} from '@nestjs/common';
import { Prisma } from '@prisma/client';
import { Request, Response } from 'express';

@Catch()
export class AllExceptionsFilter implements ExceptionFilter {
  private readonly logger = new Logger(AllExceptionsFilter.name);

  catch(exception: unknown, host: ArgumentsHost) {
    const ctx = host.switchToHttp();
    const response = ctx.getResponse<Response>();
    const request = ctx.getRequest<Request>();

    let status = HttpStatus.INTERNAL_SERVER_ERROR;
    let message: string | string[] | object = 'Internal server error';

    if (exception instanceof HttpException) {
      status = exception.getStatus();
      const res = exception.getResponse();
      message = typeof res === 'string' ? res : ((res as Record<string, unknown>).message ?? res);
    } else if (exception instanceof Prisma.PrismaClientKnownRequestError) {
      status = this.mapPrismaStatus(exception);
      message = this.mapPrismaMessage(exception);
      this.logger.warn(`Prisma ${exception.code}: ${exception.message}`);
    } else if (exception instanceof Prisma.PrismaClientValidationError) {
      status = HttpStatus.BAD_REQUEST;
      message = 'Invalid query or payload for database operation';
      this.logger.warn(exception.message);
    } else if (exception instanceof Error) {
      message = 'Internal server error';
      this.logger.error(exception.message, exception.stack);
    } else {
      this.logger.error('Unknown exception', exception as object);
    }

    response.status(status).json({
      statusCode: status,
      timestamp: new Date().toISOString(),
      path: request.url,
      method: request.method,
      message,
    });
  }

  private mapPrismaStatus(err: Prisma.PrismaClientKnownRequestError): number {
    switch (err.code) {
      case 'P2002':
        return HttpStatus.CONFLICT;
      case 'P2025':
        return HttpStatus.NOT_FOUND;
      case 'P2003':
      case 'P2014':
        return HttpStatus.BAD_REQUEST;
      default:
        return HttpStatus.BAD_REQUEST;
    }
  }

  private mapPrismaMessage(err: Prisma.PrismaClientKnownRequestError): string {
    if (err.code === 'P2002') {
      return 'A record with this unique value already exists';
    }
    if (err.code === 'P2025') {
      return 'Record not found';
    }
    if (err.code === 'P2003' || err.code === 'P2014') {
      return 'Related record is missing or invalid';
    }
    return 'Database constraint prevented this operation';
  }
}
