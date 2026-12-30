import { FilePreview, UploadStatus } from '../data/objects/file-preview';
import { ApiService } from '../services/api.service';

const TRANSCRIPT_TIMEOUT_MS = 30000;

/** The voice message among the files a composer gave, which is sent on its own; null if there is none. */
export function voiceMessageOf(files: FilePreview[]): FilePreview | null {
  return files.length === 1 && files[0].mimeType.startsWith('audio/') && files[0].name.includes('Voice message')
    ? files[0] : null;
}

/** The transcript of a voice message the composer uploads, once it is there (else a stand-in text). */
export function transcriptOf(voice: FilePreview): Promise<string> {
  const started = Date.now();
  return new Promise(resolve => {
    const check = () => {
      if (voice.transcript) return resolve(voice.transcript);
      if (voice.uploadStatus === 'failed') return resolve('Voice message (transcription failed)');
      if (Date.now() - started > TRANSCRIPT_TIMEOUT_MS) return resolve('Voice message');
      setTimeout(check, 200);
    };
    check();
  });
}

/** Files a composer couldn't upload yet (it uploads them as they are attached) go now. */
export async function uploadPending(files: FilePreview[], api: Pick<ApiService, 'uploadFiles'>): Promise<void> {
  const pending = files.filter(file => file.uploadStatus === UploadStatus.PENDING);
  if (!pending.length) return;
  try {
    const uploaded = await api.uploadFiles(pending);
    pending.forEach((file, index) => {
      file.uploadStatus = UploadStatus.COMPLETED;
      file.id = uploaded[index]?.fileId || file.id;
      file.transcript = uploaded[index]?.transcript || file.transcript;
    });
  } catch (error) {
    pending.forEach(file => {
      file.uploadStatus = UploadStatus.FAILED;
      file.error = 'Upload failed';
    });
    throw error;
  }
}
