import { Controller, Get, Param, ParseUUIDPipe, Query, UseGuards } from '@nestjs/common';
import { ApiBearerAuth, ApiOperation, ApiTags } from '@nestjs/swagger';
import { Roles } from '../common/decorators/roles.decorator';
import { UserRole } from '../common/enums/user-role.enum';
import { JwtAuthGuard } from '../common/guards/jwt-auth.guard';
import { RolesGuard } from '../common/guards/roles.guard';
import { ReportsService } from './reports.service';
import { CurrentUser } from '../common/decorators/current-user.decorator';
import type { AuthenticatedUser } from '../common/decorators/current-user.decorator';
import { PaginationQueryDto } from '../common/dto/pagination-query.dto';

@ApiTags('Reports')
@ApiBearerAuth()
@UseGuards(JwtAuthGuard, RolesGuard)
@Controller('reports')
export class ReportsController {
  constructor(private readonly reportsService: ReportsService) {}

  @Get('card/:cardId')
  @Roles(UserRole.ADMIN, UserRole.STAFF, UserRole.DEALER, UserRole.CLIENT)
  @ApiOperation({ summary: 'List reports for a card (scoped to orders the user may access)' })
  findByCard(
    @Param('cardId', new ParseUUIDPipe()) cardId: string,
    @CurrentUser() user: AuthenticatedUser,
  ) {
    return this.reportsService.findByCard(cardId, user);
  }

  @Get()
  @Roles(UserRole.ADMIN, UserRole.STAFF)
  @ApiOperation({ summary: 'Paginated reports index (tenant-scoped for STAFF)' })
  findAll(@CurrentUser() user: AuthenticatedUser, @Query() query: PaginationQueryDto) {
    return this.reportsService.findAll(user, query);
  }
}
