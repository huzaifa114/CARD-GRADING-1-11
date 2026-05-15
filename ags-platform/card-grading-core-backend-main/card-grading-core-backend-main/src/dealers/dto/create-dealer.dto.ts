import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { IsEmail, IsOptional, IsString, IsUUID, MinLength } from 'class-validator';

export class CreateDealerDto {
  @ApiProperty({ example: 'Top Cards LLC' })
  @IsString()
  @MinLength(2)
  companyName!: string;

  @ApiProperty({ example: 'Alex Johnson' })
  @IsString()
  @MinLength(2)
  contactName!: string;

  @ApiProperty({ example: 'contact@topcards.com' })
  @IsEmail()
  email!: string;

  @ApiPropertyOptional({ example: '+1-555-0100' })
  @IsString()
  @IsOptional()
  phone?: string;

  @ApiPropertyOptional({ example: '123 Main St, NY, USA' })
  @IsString()
  @IsOptional()
  address?: string;

  @ApiPropertyOptional({
    description: 'Optional User id to link this dealer profile to a user account',
  })
  @IsUUID()
  @IsOptional()
  userId?: string;

  @ApiPropertyOptional({ description: 'ADMIN only — assign to another tenant' })
  @IsUUID()
  @IsOptional()
  organizationId?: string;
}
