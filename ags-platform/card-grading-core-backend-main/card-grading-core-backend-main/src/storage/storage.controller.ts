import { BadRequestException, Body, Controller, Get, Post, Query, UseGuards } from '@nestjs/common';
import { ApiBearerAuth, ApiOperation, ApiTags } from '@nestjs/swagger';
import { Roles } from '../common/decorators/roles.decorator';
import { UserRole } from '../common/enums/user-role.enum';
import { JwtAuthGuard } from '../common/guards/jwt-auth.guard';
import { RolesGuard } from '../common/guards/roles.guard';
import { CurrentUser } from '../common/decorators/current-user.decorator';
import type { AuthenticatedUser } from '../common/decorators/current-user.decorator';
import { PresignUploadDto } from './dto/presign-upload.dto';
import { StorageService } from './storage.service';

@ApiTags('Storage')
@ApiBearerAuth()
@UseGuards(JwtAuthGuard, RolesGuard)
@Controller('storage')
export class StorageController {
  constructor(private readonly storage: StorageService) {}

  @Post('presign-upload')
  @Roles(UserRole.ADMIN, UserRole.STAFF, UserRole.DEALER)
  @ApiOperation({ summary: 'Issue a short-lived presigned PUT URL for a private scan object' })
  presignUpload(@Body() dto: PresignUploadDto, @CurrentUser() user: AuthenticatedUser) {
    const key = this.storage.buildPrivateObjectKey(user.organizationId, dto.extension);
    return this.storage.getPresignedPutUrl(key, dto.contentType);
  }

  @Get('presign-read')
  @Roles(UserRole.ADMIN, UserRole.STAFF, UserRole.DEALER)
  @ApiOperation({ summary: 'Issue a short-lived presigned GET URL for an object key in your org' })
  async presignRead(@Query('key') key: string, @CurrentUser() user: AuthenticatedUser) {
    if (!key || key.length < 8) {
      throw new BadRequestException('key query parameter is required');
    }
    this.storage.assertKeyBelongsToOrganization(key, user.organizationId);
    const url = await this.storage.getPresignedGetUrl(key);
    return { url, key, expiresInSeconds: this.storage.getPresignExpiresSeconds() };
  }
}
