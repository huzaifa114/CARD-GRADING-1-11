import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { IsEmail, IsOptional, IsString, IsUUID, MinLength } from 'class-validator';

export class CreateClientDto {
  @ApiProperty({ example: 'Maria Garcia' })
  @IsString()
  @MinLength(2)
  name!: string;

  @ApiProperty({ example: 'maria@example.com' })
  @IsEmail()
  email!: string;

  @ApiPropertyOptional({ example: '+1-555-0190' })
  @IsString()
  @IsOptional()
  phone?: string;

  @ApiPropertyOptional({ example: '500 Sunset Blvd, LA, USA' })
  @IsString()
  @IsOptional()
  address?: string;

  @ApiPropertyOptional({ description: 'ADMIN only — assign to another tenant' })
  @IsOptional()
  @IsUUID()
  organizationId?: string;
}
