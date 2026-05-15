import { ApiProperty } from '@nestjs/swagger';
import { IsIn, IsString, MinLength } from 'class-validator';

const EXT = ['jpg', 'jpeg', 'png', 'webp'] as const;

export class PresignUploadDto {
  @ApiProperty({ example: 'image/jpeg' })
  @IsString()
  @MinLength(3)
  contentType!: string;

  @ApiProperty({ example: 'jpg', enum: EXT })
  @IsString()
  @IsIn([...EXT])
  extension!: (typeof EXT)[number];
}
