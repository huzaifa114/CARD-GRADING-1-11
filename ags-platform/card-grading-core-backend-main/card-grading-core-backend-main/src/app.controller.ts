import { Controller, Get } from '@nestjs/common';
import { ApiOperation, ApiTags } from '@nestjs/swagger';
import { SkipThrottle } from '@nestjs/throttler';
import { Public } from './common/decorators/public.decorator';

@ApiTags('Health')
@Controller()
export class AppController {
  @Public()
  @SkipThrottle()
  @Get('health')
  @ApiOperation({ summary: 'Liveness check' })
  health() {
    return {
      status: 'ok',
      service: 'card-grading-backend',
      timestamp: new Date().toISOString(),
    };
  }
}
