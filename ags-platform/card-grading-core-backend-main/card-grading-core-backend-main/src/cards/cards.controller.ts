import {
  Body,
  Controller,
  Delete,
  Get,
  Param,
  ParseUUIDPipe,
  Patch,
  Post,
  Query,
  UseGuards,
} from '@nestjs/common';
import { ApiBearerAuth, ApiOperation, ApiTags } from '@nestjs/swagger';
import { Roles } from '../common/decorators/roles.decorator';
import { UserRole } from '../common/enums/user-role.enum';
import { JwtAuthGuard } from '../common/guards/jwt-auth.guard';
import { RolesGuard } from '../common/guards/roles.guard';
import { CardsService } from './cards.service';
import { CreateCardDto } from './dto/create-card.dto';
import { UpdateCardStatusDto } from './dto/update-card-status.dto';
import { UpdateCardDto } from './dto/update-card.dto';
import { CurrentUser } from '../common/decorators/current-user.decorator';
import type { AuthenticatedUser } from '../common/decorators/current-user.decorator';
import { PaginationQueryDto } from '../common/dto/pagination-query.dto';

@ApiTags('Cards')
@ApiBearerAuth()
@UseGuards(JwtAuthGuard, RolesGuard)
@Controller('cards')
export class CardsController {
  constructor(private readonly cardsService: CardsService) {}

  @Get()
  @Roles(UserRole.ADMIN, UserRole.STAFF, UserRole.DEALER, UserRole.CLIENT)
  @ApiOperation({ summary: 'List cards visible to the current user' })
  findAll(@CurrentUser() user: AuthenticatedUser, @Query() query: PaginationQueryDto) {
    return this.cardsService.findAll(user, query);
  }

  @Get(':id')
  @Roles(UserRole.ADMIN, UserRole.STAFF, UserRole.DEALER, UserRole.CLIENT)
  @ApiOperation({ summary: 'Get a card by id' })
  findOne(@Param('id', new ParseUUIDPipe()) id: string, @CurrentUser() user: AuthenticatedUser) {
    return this.cardsService.findOne(id, user);
  }

  @Get(':id/grading-result')
  @Roles(UserRole.ADMIN, UserRole.STAFF, UserRole.DEALER, UserRole.CLIENT)
  @ApiOperation({ summary: 'Latest immutable grading result plus denormalized card scores' })
  gradingResult(
    @Param('id', new ParseUUIDPipe()) id: string,
    @CurrentUser() user: AuthenticatedUser,
  ) {
    return this.cardsService.gradingResult(id, user);
  }

  @Post()
  @Roles(UserRole.ADMIN, UserRole.STAFF, UserRole.DEALER)
  @ApiOperation({ summary: 'Create a card under an order (requires rawImageUrl)' })
  create(@Body() dto: CreateCardDto, @CurrentUser() user: AuthenticatedUser) {
    return this.cardsService.create(dto, user);
  }

  @Patch(':id')
  @Roles(UserRole.ADMIN, UserRole.STAFF)
  @ApiOperation({ summary: 'Update card metadata (not grading scores)' })
  update(
    @Param('id', new ParseUUIDPipe()) id: string,
    @Body() dto: UpdateCardDto,
    @CurrentUser() user: AuthenticatedUser,
  ) {
    return this.cardsService.update(id, dto, user);
  }

  @Patch(':id/status')
  @Roles(UserRole.ADMIN, UserRole.STAFF)
  @ApiOperation({ summary: 'Update only the status of a card' })
  updateStatus(
    @Param('id', new ParseUUIDPipe()) id: string,
    @Body() dto: UpdateCardStatusDto,
    @CurrentUser() user: AuthenticatedUser,
  ) {
    return this.cardsService.updateStatus(id, dto.status, user);
  }

  @Delete(':id')
  @Roles(UserRole.ADMIN)
  @ApiOperation({ summary: 'Delete a card (ADMIN only)' })
  remove(@Param('id', new ParseUUIDPipe()) id: string, @CurrentUser() user: AuthenticatedUser) {
    return this.cardsService.remove(id, user);
  }
}
