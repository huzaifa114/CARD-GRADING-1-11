import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { IsInt, IsOptional, IsString, IsUUID, IsUrl, Max, Min, MinLength, ValidateIf } from 'class-validator';

export class CreateCardDto {
  @ApiProperty({ description: 'Order this card belongs to' })
  @IsUUID()
  orderId!: string;

  @ApiProperty({ example: '1986 Fleer Michael Jordan #57' })
  @IsString()
  @MinLength(2)
  title!: string;

  @ApiPropertyOptional({ example: 'Michael Jordan' })
  @IsString()
  @IsOptional()
  playerName?: string;

  @ApiPropertyOptional({ example: 1986, minimum: 1900, maximum: 2100 })
  @IsInt()
  @Min(1900)
  @Max(2100)
  @IsOptional()
  year?: number;

  @ApiPropertyOptional({ example: 'Fleer' })
  @IsString()
  @IsOptional()
  brand?: string;

  @ApiPropertyOptional({ example: 'Premier' })
  @IsString()
  @IsOptional()
  setName?: string;

  @ApiPropertyOptional({ example: '#57' })
  @IsString()
  @IsOptional()
  cardNumber?: string;

  @ApiPropertyOptional({ description: 'Public HTTPS URL to raw scan (use this or rawImageKey)' })
  @ValidateIf((o: CreateCardDto) => !o.rawImageKey)
  @IsUrl({ protocols: ['http', 'https'], require_protocol: true })
  rawImageUrl?: string;

  @ApiPropertyOptional({
    description: 'Private object key after presigned upload (e.g. orgs/.../cards/....jpg)',
  })
  @ValidateIf((o: CreateCardDto) => !o.rawImageUrl)
  @IsString()
  @MinLength(4)
  rawImageKey?: string;

  @ApiPropertyOptional({ description: 'URL to the processed image' })
  @IsUrl()
  @IsOptional()
  processedImageUrl?: string;
}
