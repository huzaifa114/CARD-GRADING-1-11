import { BadRequestException, Injectable, Logger } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { GetObjectCommand, PutObjectCommand, S3Client } from '@aws-sdk/client-s3';
import { getSignedUrl } from '@aws-sdk/s3-request-presigner';
import {
  BlobSASPermissions,
  BlobServiceClient,
  SASProtocol,
  StorageSharedKeyCredential,
  generateBlobSASQueryParameters,
} from '@azure/storage-blob';
import { randomUUID } from 'crypto';

export type StorageDriver = 's3' | 'azure';

@Injectable()
export class StorageService {
  private readonly logger = new Logger(StorageService.name);
  private readonly driver: StorageDriver;
  private readonly presignTtl: number;

  private readonly s3Bucket: string;
  private readonly s3Region: string;
  private readonly s3Endpoint: string;

  private readonly azureAccount: string;
  private readonly azureKey: string;
  private readonly azureContainer: string;

  constructor(private readonly config: ConfigService) {
    const d = (this.config.get<string>('app.storage.driver') ?? 's3').toLowerCase();
    this.driver = d === 'azure' ? 'azure' : 's3';
    this.presignTtl = this.config.get<number>('app.s3.presignExpiresSeconds') ?? 900;

    this.s3Bucket = this.config.get<string>('app.s3.bucket') ?? '';
    this.s3Region = this.config.get<string>('app.s3.region') ?? '';
    this.s3Endpoint = this.config.get<string>('app.s3.endpoint') ?? '';

    this.azureAccount = this.config.get<string>('app.azureStorage.account') ?? '';
    this.azureKey = this.config.get<string>('app.azureStorage.accountKey') ?? '';
    this.azureContainer = this.config.get<string>('app.azureStorage.container') ?? '';
  }

  isConfigured(): boolean {
    if (this.driver === 'azure') {
      return Boolean(this.azureAccount && this.azureKey && this.azureContainer);
    }
    return Boolean(this.s3Bucket && this.s3Region);
  }

  assertConfigured(): void {
    if (!this.isConfigured()) {
      throw new BadRequestException(
        this.driver === 'azure'
          ? 'Azure Blob is not configured (AZURE_STORAGE_ACCOUNT, AZURE_STORAGE_KEY, AZURE_STORAGE_CONTAINER).'
          : 'S3 is not configured (S3_BUCKET and S3_REGION / AWS_REGION).',
      );
    }
  }

  buildPrivateObjectKey(organizationId: string, extension: string): string {
    const safeExt = extension.replace(/^\./, '').toLowerCase();
    return `orgs/${organizationId}/cards/${randomUUID()}.${safeExt}`;
  }

  assertKeyBelongsToOrganization(key: string, organizationId: string): void {
    const prefix = `orgs/${organizationId}/`;
    if (!key.startsWith(prefix)) {
      throw new BadRequestException('Invalid object key for this organization');
    }
  }

  async getPresignedPutUrl(key: string, contentType: string): Promise<{ url: string; key: string }> {
    this.assertConfigured();
    if (this.driver === 'azure') {
      return this.azurePresignPut(key, contentType);
    }
    return this.s3PresignPut(key, contentType);
  }

  async getPresignedGetUrl(key: string): Promise<string> {
    this.assertConfigured();
    if (this.driver === 'azure') {
      return this.azurePresignGet(key);
    }
    return this.s3PresignGet(key);
  }

  getPresignExpiresSeconds(): number {
    return this.presignTtl;
  }

  private createS3Client(): S3Client {
    try {
      return new S3Client({
        region: this.s3Region,
        endpoint: this.s3Endpoint || undefined,
        forcePathStyle: Boolean(this.s3Endpoint),
      });
    } catch (err) {
      this.logger.error('Failed to construct S3 client', err as Error);
      throw new BadRequestException('S3 client misconfiguration');
    }
  }

  private async s3PresignPut(key: string, contentType: string): Promise<{ url: string; key: string }> {
    const client = this.createS3Client();
    const cmd = new PutObjectCommand({
      Bucket: this.s3Bucket,
      Key: key,
      ContentType: contentType,
    });
    const url = await getSignedUrl(client, cmd, { expiresIn: this.presignTtl });
    return { url, key };
  }

  private async s3PresignGet(key: string): Promise<string> {
    const client = this.createS3Client();
    const cmd = new GetObjectCommand({ Bucket: this.s3Bucket, Key: key });
    return getSignedUrl(client, cmd, { expiresIn: this.presignTtl });
  }

  private azureCredential(): StorageSharedKeyCredential {
    return new StorageSharedKeyCredential(this.azureAccount, this.azureKey);
  }

  private async azurePresignPut(key: string, contentType: string): Promise<{ url: string; key: string }> {
    const cred = this.azureCredential();
    const startsOn = new Date(Date.now() - 60_000);
    const expiresOn = new Date(Date.now() + this.presignTtl * 1000);
    const sas = generateBlobSASQueryParameters(
      {
        containerName: this.azureContainer,
        blobName: key,
        permissions: BlobSASPermissions.parse('cw'),
        startsOn,
        expiresOn,
        protocol: SASProtocol.Https,
        contentType,
      },
      cred,
    ).toString();
    const base = `https://${this.azureAccount}.blob.core.windows.net/${this.azureContainer}/${encodeBlobPath(key)}`;
    return { url: `${base}?${sas}`, key };
  }

  private async azurePresignGet(key: string): Promise<string> {
    const cred = this.azureCredential();
    const startsOn = new Date(Date.now() - 60_000);
    const expiresOn = new Date(Date.now() + this.presignTtl * 1000);
    const sas = generateBlobSASQueryParameters(
      {
        containerName: this.azureContainer,
        blobName: key,
        permissions: BlobSASPermissions.parse('r'),
        startsOn,
        expiresOn,
        protocol: SASProtocol.Https,
      },
      cred,
    ).toString();
    const base = `https://${this.azureAccount}.blob.core.windows.net/${this.azureContainer}/${encodeBlobPath(key)}`;
    return `${base}?${sas}`;
  }
}

function encodeBlobPath(key: string): string {
  return key
    .split('/')
    .map((seg) => encodeURIComponent(seg))
    .join('/');
}
