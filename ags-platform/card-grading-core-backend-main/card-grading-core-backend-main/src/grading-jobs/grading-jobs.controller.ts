import {
  Body,
  Controller,
  Get,
  Param,
  ParseUUIDPipe,
  Patch,
  Post,
  UseGuards,
} from '@nestjs/common';
import { ApiBearerAuth, ApiOperation, ApiTags } from '@nestjs/swagger';
import { Roles } from '../common/decorators/roles.decorator';
import { UserRole } from '../common/enums/user-role.enum';
import { JwtAuthGuard } from '../common/guards/jwt-auth.guard';
import { RolesGuard } from '../common/guards/roles.guard';
import { CurrentUser } from '../common/decorators/current-user.decorator';
import type { AuthenticatedUser } from '../common/decorators/current-user.decorator';
import { CreateGradingJobDto } from './dto/create-grading-job.dto';
import { UpdateGradingJobStatusDto } from './dto/update-grading-job-status.dto';
import { GradingJobsService } from './grading-jobs.service';

@ApiTags('Grading Jobs')
@ApiBearerAuth()
@UseGuards(JwtAuthGuard, RolesGuard)
@Controller('grading-jobs')
export class GradingJobsController {
  constructor(private readonly gradingJobsService: GradingJobsService) {}

  @Post()
  @Roles(UserRole.ADMIN, UserRole.STAFF)
  @ApiOperation({ summary: 'Submit a card for grading (will dispatch to Python service)' })
  create(@Body() dto: CreateGradingJobDto, @CurrentUser() user: AuthenticatedUser) {
    return this.gradingJobsService.create(dto, user);
  }

  @Get(':id')
  @Roles(UserRole.ADMIN, UserRole.STAFF, UserRole.DEALER)
  @ApiOperation({ summary: 'Get a grading job by id' })
  findOne(@Param('id', new ParseUUIDPipe()) id: string, @CurrentUser() user: AuthenticatedUser) {
    return this.gradingJobsService.findOne(id, user);
  }

  @Patch(':id/status')
  @Roles(UserRole.ADMIN, UserRole.STAFF)
  @ApiOperation({
    summary: 'Update the status of a grading job (typically called by the Python service)',
  })
  updateStatus(
    @Param('id', new ParseUUIDPipe()) id: string,
    @Body() dto: UpdateGradingJobStatusDto,
    @CurrentUser('userId') userId: string,
  ) {
    return this.gradingJobsService.updateStatus(id, dto, userId);
  }
}
