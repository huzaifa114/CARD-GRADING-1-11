import { Body, Controller, Headers, Post, UnauthorizedException } from '@nestjs/common';
import { ApiOperation, ApiTags } from '@nestjs/swagger';
import { SkipThrottle } from '@nestjs/throttler';
import { ConfigService } from '@nestjs/config';
import { Public } from '../common/decorators/public.decorator';
import { timingSafeEqualString } from '../common/utils/secure-compare';
import { CompleteGradingWebhookDto } from '../grading-jobs/dto/grading-scores.dto';
import { GradingJobsService } from '../grading-jobs/grading-jobs.service';

@ApiTags('Webhooks')
@Controller('webhooks')
export class GradingWebhookController {
  constructor(
    private readonly gradingJobs: GradingJobsService,
    private readonly config: ConfigService,
  ) {}

  @Public()
  @SkipThrottle()
  @Post('grading/complete')
  @ApiOperation({
    summary: 'Python grading worker callback (secured with X-Grading-Callback-Secret)',
  })
  async complete(
    @Headers('x-grading-callback-secret') secret: string | undefined,
    @Body() dto: CompleteGradingWebhookDto,
  ) {
    const expected = this.config.get<string>('app.gradingWebhookSecret') ?? '';
    if (!expected || !secret || !timingSafeEqualString(secret, expected)) {
      throw new UnauthorizedException('Invalid grading callback secret');
    }
    return this.gradingJobs.ingestExternalCompletion(dto);
  }
}
