import { Injectable } from '@angular/core';
import { HttpClient, HttpHeaders, HttpParams } from '@angular/common/http';
import { lastValueFrom } from 'rxjs';
import { Message } from '../data/objects/message';
import { environment } from '../environments/environment';
import { Conversation } from '../data/objects/conversation';
import { AppSettings } from '../models/settings.model';
import { FilePreview } from '../data/objects/file-preview';
import {
  ICatalogFile,
  IConversationSelection,
  IFetchModelsResponse,
  IImportResult,
  IModelCreate,
  IModelOut,
  IModelTestResult,
  IModelUpdate,
  IPersonaCreate,
  IPersonaOut,
  IPersonaUpdate,
  IProviderOut,
  IPublicModel,
  IPublicPersona,
  ISkillCreate,
  ISkillImportResult,
  ISkillOut,
  ISkillUpdate,
  IToolStatus,
} from '../data/models/catalog.model';
import { IApiConversationCreate, IApiConversationUpdate, IConversationFile } from '../data/models/api.model';
import { IContextSize, ISystemPrompt, IConversationSummary } from '../data/models/conversation.model';
import { IChatSearchResult } from '../data/models/chat-search.model';
import { FilePreviewSize, IAllFiles, IChatFile } from '../data/models/file.model';
import { IConversationSpeech, ISpeech, ISpeechPrompts, ISpeechScript, ISpeechVoices } from '../data/models/speech.model';
import {
  IStory, IStoryBuilder, IStoryCast, IStoryCastChange, IStoryMarkLine, IStoryPlace, IStorySceneChange, IStorySource, IStorySpeakAgain, IStoryStart,
  IStoryVoicePrice
} from '../data/models/story.model';
import {
  IKBFile,
  IKBMemory,
  IKBNote,
  IKBNoteList,
  IKBNoteUpdate,
  IKBNoteWrite,
  IKBReviewResult,
  IKBRevision,
  IKBSearchHit,
  IKBVault,
  NoteStatus
} from '../data/models/knowledge-base.model';
import {
  IMcpConfig,
  IMcpConnectResult,
  McpAutoAcceptScope,
  McpElicitationAction,
  IMcpServerCreate,
  IMcpServerList,
  IMcpServerOut,
  IMcpServerUpdate,
  IMcpTestResult
} from '../data/models/mcp.model';

/**
 * Response from file upload endpoint
 */
export interface UploadedFileResponse {
  fileId: string;
  transcript?: string;  // Present only for audio files
}


@Injectable({
  providedIn: 'root'
})
export class ApiService {
  // Use the environment configuration to get
  private baseUrl: string = environment.apiUrl;
  public csrfToken: string | null = null;

  constructor(private http: HttpClient) {
    // Development only - handle self-signed certificates
    //if (!environment.production) {
    //  process.env['NODE_TLS_REJECT_UNAUTHORIZED'] = '0';
    //}
    // TODO: Either enable or remove this

    // Try to read CSRF token from cookie on initialization
    this.readCsrfTokenFromCookie();
  }

  // Read CSRF token from cookie
  private readCsrfTokenFromCookie(): void {
    // Simple cookie parser
    const cookies = document.cookie.split(';');
    for (const cookie of cookies) {
      const [name, value] = cookie.trim().split('=');
      if (name === 'csrf_token') {
        this.csrfToken = decodeURIComponent(value);
        console.log('CSRF token loaded from cookie:', this.csrfToken);
        return;
      }
    }
    console.warn('No CSRF token found in cookies');
  }

  // Headers setup method
  private getHeaders(): HttpHeaders {
    const headers: any = {
      'Content-Type': 'application/json',
    };

    // Try to read from cookie if not already set
    if (!this.csrfToken) {
      this.readCsrfTokenFromCookie();
    }

    // Add CSRF token if available
    if (this.csrfToken) {
      headers['X-CSRF-Token'] = this.csrfToken;
    } else {
      console.warn('No CSRF token available when building headers');
    }

    return new HttpHeaders(headers);
  }

  private getHttpOptions() {
    return {
      headers: this.getHeaders(),  // Headers
      // TODO: Do we still need this now that we have the auth.guard?
      withCredentials: true  // Cookies
    };
  }

  // Extract CSRF token from response headers
  public extractCsrfToken(response: any): void {
    console.log('Extracting CSRF token from response:', response);

    // First try to read from cookie (primary method now)
    this.readCsrfTokenFromCookie();

    // Also check headers for backward compatibility
    if (response && response.headers) {
      // Debug: Log all available headers
      console.log('Available headers:');
      response.headers.keys().forEach((key: string) => {
        console.log(`  ${key}: ${response.headers.get(key)}`);
      });

      // Try different case variations
      const token = response.headers.get('X-CSRF-Token') ||
        response.headers.get('x-csrf-token') ||
        response.headers.get('X-Csrf-Token');

      console.log('CSRF token from headers:', token);
      if (token && !this.csrfToken) {
        // Only use header token if cookie wasn't found
        this.csrfToken = token;
        console.log('CSRF token updated from headers:', this.csrfToken);
      }
    }

    if (!this.csrfToken) {
      console.warn('No CSRF token found in cookies or headers');
    }
  }

  async getSettings(): Promise<AppSettings> {
    const endpoint = `${this.baseUrl}/api/settings`;
    try {
      return await lastValueFrom(
        this.http.get<AppSettings>(endpoint, this.getHttpOptions())
      );
    } catch (error) {
      console.error('Error fetching settings:', error);
      throw error;
    }
  }

  async saveSettings(settings: AppSettings): Promise<void> {
    const endpoint = `${this.baseUrl}/api/settings`;
    try {
      await lastValueFrom(
        this.http.put<void>(endpoint, settings, this.getHttpOptions())
      );
    } catch (error) {
      console.error('Error saving settings:', error);
      throw error;
    }
  }

  async getConversations(): Promise<Conversation[]> {
    // Use the access token via session cookie instead of passing userId
    const endpoint = `${this.baseUrl}/api/conversations`;
    console.log('Requesting conversations for current user...');

    try {
      const response = await lastValueFrom(
        this.http.get<any[]>(endpoint, {
          ...this.getHttpOptions(),
          observe: 'response'
        })
      );

      console.log('Response:', response);

      // Extract CSRF token from response headers
      this.extractCsrfToken(response);

      if (response.status === 200 && response.body) {
        // Convert plain objects to Conversation instances using the static method
        return response.body.map(data => Conversation.fromApiResponse(data));
      } else if (response.status === 204) {
        return [];
      } else {
        throw new Error(`Unexpected response: ${response.status}`);
      }
    } catch (error) {
      console.error('Error requesting conversations:', error);
      throw error;
    }
  }

  /**
   * A conversation's newest messages, oldest first, or with beforeId the page before that
   * message. The server picks them by message id: no time of this device's clock is involved,
   * and a message and the answer to it, which share their second, never end up on two sides.
   */
  async getConversationMessages(
    conversationId: string | number,
    count: number,
    beforeId?: number
  ): Promise<Message[]> {
    let params = new HttpParams().set('limit', count);
    if (beforeId !== undefined) {
      params = params.set('before_id', beforeId);
    }

    try {
      const body = await lastValueFrom(
        this.http.get<any[]>(`${this.baseUrl}/api/conversation/${conversationId}/messages`, {
          ...this.getHttpOptions(),
          params
        })
      );
      // Anything but a list is not an answer: the sync must never take it for "no messages"
      if (!Array.isArray(body)) {
        throw new Error('Unexpected response to the request for messages');
      }
      return body.map(messageData => Message.fromApiResponse(messageData));
    } catch (error) {
      console.error('Error requesting messages:', error);
      throw error;
    }
  }

  /** The user's messages that contain every word of the query, of all chats or of one (docs/chat_search.md). */
  async searchConversations(query: string, conversationId?: string): Promise<IChatSearchResult> {
    let params = new HttpParams().set('q', query);
    if (conversationId) {
      params = params.set('conversation', conversationId);
    }
    return lastValueFrom(
      this.http.get<IChatSearchResult>(`${this.baseUrl}/api/conversations/search`, { ...this.getHttpOptions(), params })
    );
  }

  /**
   * Store a message on the server. Returns the id and time (seconds) the server gave it.
   * @param storyPlace To the builder of a story: the place in it the message is about.
   */
  async sendMessage(message: Message, storyPlace?: IStoryPlace | null): Promise<{ id: number, time: number }> {
    const endpoint = `${this.baseUrl}/api/message/send`;

    // Use the new toApiSend method which handles all message types
    const body = {
      ...message.toApiSend(),
      ...(storyPlace && { storyPlace: { ...storyPlace, marks: !!storyPlace.marks } })
    };

    try {
      const response = await lastValueFrom(
        this.http.post<{ id: number, time: number }>(endpoint, body, {
          ...this.getHttpOptions(),
          observe: 'response'
        })
      );

      if (response.status === 201) {
        return response.body!;
      } else if (response.status === 400) {
        throw new Error('Bad Request: Please check the input data');
      } else if (response.status === 500) {
        throw new Error('Server Error: Please try again later');
      } else {
        throw new Error(`Unexpected response: ${response.status}`);
      }  // TODO: How do we want to handle errors?
    } catch (error) {
      console.error('Error sending message:', error);
      throw error;
    }
  }

  async generateMessage(lastMessage: Message, participant: string, settings: AppSettings): Promise<Message> {
    const endpoint = `${this.baseUrl}/api/message/generate`;
    const body = { ...lastMessage.toApiGenerate(participant) };
    try {
      const response = await lastValueFrom(
        this.http.post<any>(endpoint, body, { ...this.getHttpOptions() })
      );

      // Use the new fromApiResponse method which handles all message types
      return Message.fromApiResponse(response);
    } catch (error) {
      console.error('Error generating message:', error);
      throw error;
    }
  }

  async sendAndGenerateMessage(
    message: Message,
    generateResponse: boolean = true
  ): Promise<{ userMessageId: number; userMessageTime: number; aiMessage?: Message }> {
    const endpoint = `${this.baseUrl}/api/message/send-and-generate`;

    // Build request body combining message and generation settings
    const body: any = {
      ...message.toApiSend(),
      generateResponse: generateResponse,
      aiParticipant: 'Assistant'
    };
    try {
      const response = await lastValueFrom(
        this.http.post<any>(endpoint, body, { ...this.getHttpOptions() })
      );

      // Response contains both user message ID and optional AI message
      const result: { userMessageId: number; userMessageTime: number; aiMessage?: Message } = {
        userMessageId: response.userMessage.id,
        userMessageTime: response.userMessage.time
      };

      if (response.aiMessage) {
        result.aiMessage = Message.fromApiResponse(response.aiMessage);
      }

      return result;
    } catch (error) {
      console.error('Error in sendAndGenerateMessage:', error);
      throw error;
    }
  }

  /**
   * Save a new text of a message as a new version of it (docs/answer_versions.md); an agent message
   * keeps its steps. With fork the messages after it stay with the version it had, so that the new
   * one can be answered.
   */
  async patchMessage(
    conversationId: string | number, messageId: number, content: string, version: number, fork = false
  ): Promise<Message> {
    const endpoint = `${this.baseUrl}/api/message/patch`;
    const body = {
      id: messageId,
      conversationId: conversationId,
      content: content,
      version: version,
      newVersion: true,
      ...(fork && { fork })
    };

    try {
      const response = await lastValueFrom(
        this.http.patch<any>(endpoint, body, { ...this.getHttpOptions() })
      );
      return Message.fromApiResponse({ id: messageId, conversationId, content, ...response });
    } catch (error) {
      console.error('Error patching message:', error);
      throw error;
    }
  }

  /** Insert a text message of the user, the assistant or the system before or after a message; nothing answers it. */
  async insertMessage(
    conversationId: string, messageId: number, position: 'before' | 'after', roleName: 'user' | 'Assistant' | 'system',
    content: string
  ): Promise<Message> {
    const response = await lastValueFrom(
      this.http.post<any>(
        `${this.baseUrl}/api/message/insert`,
        { conversationId, messageId, position, roleName, content },
        this.getHttpOptions()
      )
    );
    return Message.fromApiResponse(response);
  }

  // Delete a message
  async deleteMessage(conversationId: string | number, messageId: number): Promise<void> {
    const endpoint = `${this.baseUrl}/api/message/delete/${conversationId}/${messageId}`;

    try {
      await lastValueFrom(
        this.http.delete(endpoint, { ...this.getHttpOptions() })
      );
    } catch (error) {
      console.error('Error deleting message:', error);
      throw error;
    }
  }

  // Rate a message (thumbs up or thumbs down)
  async rateMessage(messageId: number, conversationId: string, rating: number | null): Promise<Message> {
    const endpoint = `${this.baseUrl}/api/message/rate`;
    const body = {
      id: messageId,
      conversationId: conversationId,
      rating: rating
    };

    try {
      const response = await lastValueFrom(
        this.http.post<any>(endpoint, body, { ...this.getHttpOptions() })
      );

      return Message.fromApiResponse(response);
    } catch (error) {
      console.error('Error rating message:', error);
      throw error;
    }
  }

  /**
   * Show another version of a message (docs/answer_versions.md); the message as the server now has it.
   */
  async switchAlternative(conversationId: string, messageId: number, position: number): Promise<Message> {
    const response = await lastValueFrom(this.http.post<any>(
      `${this.baseUrl}/api/message/alternatives/switch`,
      { conversationId, messageId, position },
      this.getHttpOptions()
    ));
    return Message.fromApiResponse(response);
  }

  /**
   * Show a message that isn't shown, as it follows another version of a message before it, or with
   * position another version of it (docs/answer_versions.md).
   */
  async showMessage(conversationId: string, messageId: number, position: number | null): Promise<void> {
    await lastValueFrom(this.http.post<void>(
      `${this.baseUrl}/api/message/alternatives/show`,
      { conversationId, messageId, position },
      this.getHttpOptions()
    ));
  }

  /**
   * Delete the version of a message that is shown: the server shows the next one (docs/answer_versions.md).
   */
  async deleteAlternative(conversationId: string, messageId: number): Promise<Message> {
    const response = await lastValueFrom(this.http.post<any>(
      `${this.baseUrl}/api/message/alternatives/delete`,
      { conversationId, messageId },
      this.getHttpOptions()
    ));
    return Message.fromApiResponse(response);
  }

  // Regenerate an AI message
  async regenerateMessage(messageId: number, conversationId: string): Promise<Message> {
    const endpoint = `${this.baseUrl}/api/message/regenerate`;
    const body = {
      id: messageId,
      conversationId: conversationId
    };

    try {
      const response = await lastValueFrom(
        this.http.post<any>(endpoint, body, { ...this.getHttpOptions() })
      );

      return Message.fromApiResponse(response);
    } catch (error) {
      console.error('Error regenerating message:', error);
      throw error;
    }
  }

  // Method for file upload
  async uploadFiles(files: FilePreview[]): Promise<UploadedFileResponse[]> {
    const endpoint = `${this.baseUrl}/api/files/upload`;

    // Convert FilePreview to FormData and upload
    const formData = new FormData();
    files.forEach(fp => {
      if (fp.file) {
        formData.append('files', fp.file, fp.name);
      }
    });

    try {
      // Upload files and return their server IDs (and transcripts for audio)
      // Get existing headers with CSRF token
      const baseHeaders = this.getHeaders();

      // For multipart/form-data, we need to let the browser set Content-Type with boundary
      // So we create new headers without Content-Type but keep other headers like CSRF
      let uploadHeaders = new HttpHeaders();
      baseHeaders.keys().forEach(key => {
        if (key.toLowerCase() !== 'content-type') {
          const value = baseHeaders.get(key);
          if (value) {
            uploadHeaders = uploadHeaders.set(key, value);
          }
        }
      });

      const response = await lastValueFrom(
        this.http.post<UploadedFileResponse[]>(endpoint, formData, {
          headers: uploadHeaders,
          withCredentials: true,
          reportProgress: true
        })
      );

      return response;
    } catch (error) {
      console.error('Error uploading files:', error);
      throw error;
    }
  }

  // Create a new conversation (with its model and persona, if picked)
  async createConversation(conversation: Conversation): Promise<Conversation> {
    const endpoint = `${this.baseUrl}/api/conversation/create`;
    const body: IApiConversationCreate = { name: conversation.name, participants: conversation.participants };
    if (conversation.modelId !== undefined) body.modelId = conversation.modelId;
    if (conversation.personaId !== undefined) body.personaId = conversation.personaId;
    if (conversation.personaValues !== undefined) body.personaValues = conversation.personaValues;
    if (conversation.parentId && conversation.forkMessageId) {
      body.parentId = conversation.parentId;
      body.forkMessageId = conversation.forkMessageId;
    }
    try {
      const responseData = await lastValueFrom(
        this.http.post<any>(endpoint, body, this.getHttpOptions())
      );
      return Conversation.fromApiResponse(responseData);
    } catch (error) {
      console.error('Error creating conversation:', error);
      throw error;
    }
  }

  // Generate AI title for a conversation (async, fire-and-forget friendly)
  async generateConversationTitle(conversationId: string, firstMessage: string): Promise<Conversation> {
    const endpoint = `${this.baseUrl}/api/conversation/${conversationId}/generate-title`;
    const body = { firstMessage };
    try {
      const responseData = await lastValueFrom(
        this.http.post<any>(endpoint, body, this.getHttpOptions())
      );
      return Conversation.fromApiResponse(responseData);
    } catch (error) {
      console.error('Error generating conversation title:', error);
      throw error;
    }
  }

  // Update conversation name. The current selection is sent along when known, so a backend
  // that treats missing fields as null doesn't reset the model and persona.
  async updateConversationName(id: string, name: string, selection?: IConversationSelection): Promise<Conversation> {
    const endpoint = `${this.baseUrl}/api/conversation/${id}`;
    const body: IApiConversationUpdate = { name, ...selection };
    try {
      const responseData = await lastValueFrom(
        this.http.patch<any>(endpoint, body, this.getHttpOptions())
      );
      return Conversation.fromApiResponse(responseData);
    } catch (error) {
      console.error('Error updating conversation:', error);
      throw error;
    }
  }

  // Update a conversation's model and persona. The name is sent too, since older
  // backends require it in the PATCH body.
  async updateConversationSelection(
    id: string,
    name: string,
    selection: IConversationSelection
  ): Promise<Conversation> {
    const endpoint = `${this.baseUrl}/api/conversation/${id}`;
    const body: IApiConversationUpdate = {
      name,
      modelId: selection.modelId,
      personaId: selection.personaId,
      personaValues: selection.personaValues
    };
    try {
      const responseData = await lastValueFrom(
        this.http.patch<any>(endpoint, body, this.getHttpOptions())
      );
      return Conversation.fromApiResponse(responseData);
    } catch (error) {
      console.error('Error updating conversation selection:', error);
      throw error;
    }
  }

  // Hide a conversation or unhide it
  async updateConversationHidden(id: string, name: string, hidden: boolean): Promise<Conversation> {
    const endpoint = `${this.baseUrl}/api/conversation/${id}`;
    const body: IApiConversationUpdate = { name, hidden };
    const responseData = await lastValueFrom(this.http.patch<any>(endpoint, body, this.getHttpOptions()));
    return Conversation.fromApiResponse(responseData);
  }

  /**
   * Delete conversation. Its side chats (docs/side_chats.md) are kept as conversations of their
   * own, or deleted with it.
   */
  async deleteConversation(id: string, sideChats: 'keep' | 'delete' = 'keep'): Promise<void> {
    const endpoint = `${this.baseUrl}/api/conversation/${id}?sideChats=${sideChats}`;
    try {
      await lastValueFrom(
        this.http.delete(endpoint, this.getHttpOptions())
      );
    } catch (error) {
      console.error('Error deleting conversation:', error);
      throw error;
    }
  }

  /** Make a side chat a conversation of its own (docs/side_chats.md): it gets copies of the messages it needs. */
  async promoteSideChat(id: string): Promise<Conversation> {
    const endpoint = `${this.baseUrl}/api/conversation/${id}/promote`;
    const responseData = await lastValueFrom(this.http.post<any>(endpoint, {}, this.getHttpOptions()));
    return Conversation.fromApiResponse(responseData);
  }

  /** A conversation with all its messages, as a conversation file. */
  async exportConversation(id: string): Promise<IConversationFile> {
    return await lastValueFrom(
      this.http.get<IConversationFile>(`${this.baseUrl}/api/conversation/${id}/export`, this.getHttpOptions())
    );
  }

  /** The summary the model gets instead of the conversation's oldest messages, null if it has none. */
  async getConversationSummary(id: string): Promise<IConversationSummary | null> {
    return await lastValueFrom(
      this.http.get<IConversationSummary | null>(`${this.baseUrl}/api/conversation/${id}/summary`, this.getHttpOptions())
    );
  }

  /**
   * Folds all messages of the conversation so far into its summary, now (the model writes it, which
   * takes a while). 409: no messages after the summary, 422: too short to summarize, 502: the model failed.
   */
  async summarizeConversation(conversationId: string): Promise<IConversationSummary> {
    return await lastValueFrom(
      this.http.post<IConversationSummary>(`${this.baseUrl}/api/message/summarize`, { conversationId }, this.getHttpOptions())
    );
  }

  /** About how many input tokens the next answer sends, for the conversation's model or modelId. */
  async getContextSize(conversationId: string, modelId?: number | null): Promise<IContextSize> {
    return await lastValueFrom(
      this.http.post<IContextSize>(
        `${this.baseUrl}/api/message/context-size`, { conversationId, modelId: modelId ?? null }, this.getHttpOptions())
    );
  }

  /** The system prompt the next answer gets, as its model gets it, for the conversation's model or modelId. */
  async getSystemPrompt(conversationId: string, modelId?: number | null): Promise<ISystemPrompt> {
    const params: Record<string, string> = { conversationId };
    if (modelId !== null && modelId !== undefined) params['modelId'] = String(modelId);
    return await lastValueFrom(
      this.http.get<ISystemPrompt>(`${this.baseUrl}/api/message/system-prompt`, { ...this.getHttpOptions(), params })
    );
  }

  /**
   * Sets a conversation's own system prompt, which its answers then get as it is: '' sends none,
   * null goes back to the one built from the conversation's agent. Returns what the next answer gets.
   */
  async setSystemPrompt(conversationId: string, content: string | null, modelId?: number | null): Promise<ISystemPrompt> {
    return await lastValueFrom(
      this.http.put<ISystemPrompt>(
        `${this.baseUrl}/api/message/system-prompt`, { conversationId, content, modelId: modelId ?? null }, this.getHttpOptions())
    );
  }

  /** Creates a new conversation from a conversation file (not for guests). */
  async importConversation(file: IConversationFile): Promise<Conversation> {
    const responseData = await lastValueFrom(
      this.http.post<any>(`${this.baseUrl}/api/conversation/import`, file, this.getHttpOptions())
    );
    return Conversation.fromApiResponse(responseData);
  }

  // Fetch a file by its ID
  async getFile(fileId: string): Promise<Blob> {
    const endpoint = `${this.baseUrl}/api/files/${fileId}`;
    try {
      return await lastValueFrom(
        this.http.get(endpoint, {
          ...this.getHttpOptions(),
          responseType: 'blob'
        })
      );
    } catch (error) {
      console.error('Error fetching file:', error);
      throw error;
    }
  }

  /** The files of a conversation, oldest first: its messages' attachments and what tools created in it. */
  async getConversationFiles(conversationId: string): Promise<IChatFile[]> {
    return await lastValueFrom(
      this.http.get<IChatFile[]>(`${this.baseUrl}/api/files`, {
        ...this.getHttpOptions(),
        params: { conversationId }
      })
    );
  }

  /**
   * The files of all the user's conversations, a page at a time: `limit` files after `offset`,
   * of one source ("upload", "tool") or of both.
   */
  async getAllFiles(offset: number, limit: number, source?: 'upload' | 'tool'): Promise<IAllFiles> {
    return await lastValueFrom(
      this.http.get<IAllFiles>(`${this.baseUrl}/api/files/all`, {
        ...this.getHttpOptions(),
        params: { offset, limit, ...(source ? { source } : {}) }
      })
    );
  }

  /** A preview of an image file or a PDF's first page (WebP, see FilePreviewSize); 404 for any other file. */
  async getFileThumbnail(fileId: string, size: FilePreviewSize): Promise<Blob> {
    return await lastValueFrom(
      this.http.get(`${this.baseUrl}/api/files/${encodeURIComponent(fileId)}/thumbnail`, {
        ...this.getHttpOptions(),
        params: { size },
        responseType: 'blob'
      })
    );
  }

  // Fetch extracted text content for a document
  async getFileText(fileId: string): Promise<string> {
    const endpoint = `${this.baseUrl}/api/files/${fileId}/text`;
    try {
      return await lastValueFrom(
        this.http.get(endpoint, {
          ...this.getHttpOptions(),
          responseType: 'text'
        })
      );
    } catch (error) {
      console.error('Error fetching file text:', error);
      throw error;
    }
  }

  // =========================================================================
  // Reading aloud (docs/read_aloud.md)
  // =========================================================================

  /** The speech of a conversation's messages: ready, being made or failed. */
  async getSpeech(conversationId: string): Promise<IConversationSpeech> {
    return await lastValueFrom(
      this.http.get<IConversationSpeech>(`${this.baseUrl}/api/message/speech/${conversationId}`, this.getHttpOptions())
    );
  }

  /** Make a message's speech; the server answers at once and makes it on its own. */
  async startSpeech(conversationId: string, messageId: number, again: boolean): Promise<ISpeech> {
    return await lastValueFrom(
      this.http.post<ISpeech>(`${this.baseUrl}/api/message/speech/${conversationId}/${messageId}`, { again }, this.getHttpOptions())
    );
  }

  /** The finished speech (MP3); madeAt tells one audio of a message from the next. */
  async getSpeechAudio(conversationId: string, messageId: number, madeAt: number): Promise<Blob> {
    return await lastValueFrom(
      this.http.get(`${this.baseUrl}/api/message/speech/${conversationId}/${messageId}/audio?v=${madeAt}`,
        { ...this.getHttpOptions(), responseType: 'blob' })
    );
  }

  /** What is read, there as soon as the message is rewritten. */
  async getSpeechScript(conversationId: string, messageId: number): Promise<ISpeechScript> {
    return lastValueFrom(
      this.http.get<ISpeechScript>(`${this.baseUrl}/api/message/speech/${conversationId}/${messageId}/script`,
        this.getHttpOptions())
    );
  }

  /** Stop making a message's speech, or delete it. */
  async deleteSpeech(conversationId: string, messageId: number): Promise<void> {
    await lastValueFrom(
      this.http.delete<void>(`${this.baseUrl}/api/message/speech/${conversationId}/${messageId}`, this.getHttpOptions())
    );
  }

  /** A conversation's story (docs/stories.md): null without one, 'same' if it is still this version. */
  async getStory(conversationId: string, version = ''): Promise<IStory | null | 'same'> {
    const response = await lastValueFrom(
      this.http.get<IStory | null>(this.storyUrl(conversationId, version ? `?version=${version}` : ''),
        { ...this.getHttpOptions(), observe: 'response' })
    );
    return response.status === 204 ? 'same' : response.body;
  }

  async createStory(conversationId: string, start: IStoryStart): Promise<IStory> {
    return lastValueFrom(this.http.post<IStory>(this.storyUrl(conversationId), start, this.getHttpOptions()));
  }

  async changeStory(conversationId: string, change: { title?: string; notes?: string; notesBase?: string; modelId?: number | null }): Promise<IStory> {
    return lastValueFrom(this.http.patch<IStory>(this.storyUrl(conversationId), change, this.getHttpOptions()));
  }

  async deleteStory(conversationId: string): Promise<void> {
    await lastValueFrom(this.http.delete<void>(this.storyUrl(conversationId), this.getHttpOptions()));
  }

  /** Go on with what is still to do, make the voices (of these scenes, or all), or add the chat's new messages. */
  async runStory(conversationId: string, what: 'go_on' | 'voices' | 'new_messages', scenes?: number[]): Promise<IStory> {
    return lastValueFrom(
      this.http.post<IStory>(this.storyUrl(conversationId, '/run'), { what, scenes }, this.getHttpOptions())
    );
  }

  async stopStory(conversationId: string): Promise<IStory> {
    return lastValueFrom(this.http.post<IStory>(this.storyUrl(conversationId, '/stop'), {}, this.getHttpOptions()));
  }

  async changeStoryScene(conversationId: string, sceneId: number, change: IStorySceneChange): Promise<IStory> {
    return lastValueFrom(
      this.http.patch<IStory>(this.storyUrl(conversationId, `/scene/${sceneId}`), change, this.getHttpOptions())
    );
  }

  /**
   * Take back what an answer of the builder changed (IStoryChange.id), or bring it back.
   * @param since What becomes of what was changed since: 'ask' is refused (409) if there is anything.
   */
  async turnStoryBack(conversationId: string, change: number, since: 'ask' | 'keep' | 'take' = 'ask'): Promise<IStory> {
    return lastValueFrom(
      this.http.post<IStory>(this.storyUrl(conversationId, '/back'), { change, since }, this.getHttpOptions())
    );
  }

  /** The messages a scene is from. */
  async getStorySource(conversationId: string, sceneId: number): Promise<IStorySource[]> {
    return lastValueFrom(
      this.http.get<IStorySource[]>(this.storyUrl(conversationId, `/scene/${sceneId}/source`), this.getHttpOptions())
    );
  }

  /**
   * Have a line spoken once more. 409 with a code as its detail if it isn't: 'whole' if it can only
   * be spoken again with everything around it, 'refused' if the voice service refused it before.
   */
  async speakStoryLineAgain(conversationId: string, sceneId: number, again: IStorySpeakAgain): Promise<IStory> {
    return lastValueFrom(
      this.http.post<IStory>(this.storyUrl(conversationId, `/scene/${sceneId}/again`), again, this.getHttpOptions())
    );
  }

  /** Mark a line that isn't right, or change a mark; 409 if no line says that any more. */
  async markStoryLine(conversationId: string, mark: IStoryMarkLine): Promise<IStory> {
    return lastValueFrom(this.http.post<IStory>(this.storyUrl(conversationId, '/mark'), mark, this.getHttpOptions()));
  }

  async removeStoryMark(conversationId: string, id: number): Promise<IStory> {
    return lastValueFrom(this.http.delete<IStory>(this.storyUrl(conversationId, `/mark/${id}`), this.getHttpOptions()));
  }

  /** Say yes or no to the voices the builder wants made (IStoryProposal); 409 if that isn't asked any more. */
  async answerStoryProposal(conversationId: string, id: number, yes: boolean): Promise<IStory> {
    return lastValueFrom(
      this.http.post<IStory>(this.storyUrl(conversationId, '/proposal'), { id, yes }, this.getHttpOptions())
    );
  }

  /** What is ready of a scene (MP3); audio tells one from the next (IStoryScene.audio). */
  async getStoryAudio(conversationId: string, sceneId: number, audio: string): Promise<Blob> {
    return lastValueFrom(
      this.http.get(this.storyUrl(conversationId, `/scene/${sceneId}/audio?v=${audio}`),
        { ...this.getHttpOptions(), responseType: 'blob' })
    );
  }

  /** What is left on the voice service's account; null if that isn't known or for others than admins. */
  async getStoryCredits(conversationId: string): Promise<number | null> {
    const { left } = await lastValueFrom(
      this.http.get<{ left?: number | null }>(this.storyUrl(conversationId, '/credits'), this.getHttpOptions())
    );
    return left ?? null;
  }

  /** Who speaks in a story with which voice, and the voices there are. */
  async getStoryCast(conversationId: string): Promise<IStoryCast> {
    return lastValueFrom(this.http.get<IStoryCast>(this.storyUrl(conversationId, '/cast'), this.getHttpOptions()));
  }

  /** Another voice for somebody in this story, or how they speak. What they say has no voice then until it is made. */
  async changeStoryCast(conversationId: string, change: IStoryCastChange): Promise<IStory> {
    return lastValueFrom(this.http.patch<IStory>(this.storyUrl(conversationId, '/cast'), change, this.getHttpOptions()));
  }

  /** The voices of the story's agent again. */
  async forgetStoryCast(conversationId: string): Promise<IStory> {
    return lastValueFrom(this.http.delete<IStory>(this.storyUrl(conversationId, '/cast'), this.getHttpOptions()));
  }

  /** What has to be spoken anew if somebody gets this voice; without both, with the agent's voices. */
  async getStoryVoicePrice(conversationId: string, name?: string, voice?: string): Promise<IStoryVoicePrice> {
    const about = name && voice ? `?${new URLSearchParams({ name, voice })}` : '';
    return lastValueFrom(this.http.get<IStoryVoicePrice>(this.storyUrl(conversationId, `/cast/price${about}`), this.getHttpOptions()));
  }

  /** How a voice sounds (MP3), the voice service's own sample. */
  async getStoryVoiceSample(conversationId: string, voice: string): Promise<Blob> {
    return lastValueFrom(
      this.http.get(this.storyUrl(conversationId, `/voice/${encodeURIComponent(voice)}/sample`),
        { ...this.getHttpOptions(), responseType: 'blob' })
    );
  }

  /** A line of the story with another voice (MP3). It costs what the line costs, and isn't kept. */
  async tryStoryVoice(conversationId: string, trial: { scene: number; line: number; voice: string }): Promise<Blob> {
    return lastValueFrom(
      this.http.post(this.storyUrl(conversationId, '/cast/trial'), trial, { ...this.getHttpOptions(), responseType: 'blob' })
    );
  }

  /** The chat with the story's builder. */
  async getStoryBuilder(conversationId: string): Promise<IStoryBuilder> {
    return lastValueFrom(
      this.http.post<IStoryBuilder>(this.storyUrl(conversationId, '/builder'), {}, this.getHttpOptions())
    );
  }

  private storyUrl(conversationId: string, path = ''): string {
    return `${this.baseUrl}/api/story/${conversationId}${path}`;
  }

  /** The default prompts that rewrite a message before it is read aloud. */
  async getSpeechPrompts(): Promise<ISpeechPrompts> {
    return await lastValueFrom(
      this.http.get<ISpeechPrompts>(`${this.baseUrl}/api/speech/prompts`, this.getHttpOptions())
    );
  }

  /** What the server can read with, and the voices (admins). */
  async getSpeechVoices(): Promise<ISpeechVoices> {
    return await lastValueFrom(
      this.http.get<ISpeechVoices>(`${this.baseUrl}/api/admin/speech/voices`, this.getHttpOptions())
    );
  }

  /** How a voice sounds (MP3, admins). */
  async getVoiceSample(provider: string, voice: string): Promise<Blob> {
    return await lastValueFrom(
      this.http.get(`${this.baseUrl}/api/admin/speech/voices/${provider}/${encodeURIComponent(voice)}/sample`,
        { ...this.getHttpOptions(), responseType: 'blob' })
    );
  }

  // =========================================================================
  // Model catalog: public endpoints (guests get a filtered list)
  // =========================================================================

  /** Enabled models for the picker. Empty when the catalog is empty (the environment model answers). */
  async getModels(): Promise<IPublicModel[]> {
    return await lastValueFrom(
      this.http.get<IPublicModel[]>(`${this.baseUrl}/api/models`, this.getHttpOptions())
    ) || [];
  }

  async getPersonas(): Promise<IPublicPersona[]> {
    return await lastValueFrom(
      this.http.get<IPublicPersona[]>(`${this.baseUrl}/api/personas`, this.getHttpOptions())
    ) || [];
  }

  // =========================================================================
  // Model catalog: admin endpoints (403 for everyone else)
  // =========================================================================

  /** Providers are configured on the server (catalog file and environment variables) and read-only here. */
  async getAdminProviders(): Promise<IProviderOut[]> {
    return await lastValueFrom(
      this.http.get<IProviderOut[]>(`${this.baseUrl}/api/admin/providers`, this.getHttpOptions())
    );
  }

  /** The provider's own model list (GET /models), with the ones already in the catalog marked. */
  async fetchProviderModels(id: number): Promise<IFetchModelsResponse> {
    return await lastValueFrom(
      this.http.post<IFetchModelsResponse>(
        `${this.baseUrl}/api/admin/providers/${id}/fetch-models`, {}, this.getHttpOptions()
      )
    );
  }

  async getAdminModels(): Promise<IModelOut[]> {
    return await lastValueFrom(
      this.http.get<IModelOut[]>(`${this.baseUrl}/api/admin/models`, this.getHttpOptions())
    );
  }

  async createModel(model: IModelCreate): Promise<IModelOut> {
    return await lastValueFrom(
      this.http.post<IModelOut>(`${this.baseUrl}/api/admin/models`, model, this.getHttpOptions())
    );
  }

  async updateModel(id: number, update: IModelUpdate): Promise<IModelOut> {
    return await lastValueFrom(
      this.http.put<IModelOut>(`${this.baseUrl}/api/admin/models/${id}`, update, this.getHttpOptions())
    );
  }

  async deleteModel(id: number): Promise<void> {
    await lastValueFrom(
      this.http.delete(`${this.baseUrl}/api/admin/models/${id}`, this.getHttpOptions())
    );
  }

  /** Sends a short prompt to the model and reports whether it answered. */
  async testModel(id: number): Promise<IModelTestResult> {
    return await lastValueFrom(
      this.http.post<IModelTestResult>(`${this.baseUrl}/api/admin/models/${id}/test`, {}, this.getHttpOptions())
    );
  }

  async getAdminPersonas(): Promise<IPersonaOut[]> {
    return await lastValueFrom(
      this.http.get<IPersonaOut[]>(`${this.baseUrl}/api/admin/personas`, this.getHttpOptions())
    );
  }

  async createPersona(persona: IPersonaCreate): Promise<IPersonaOut> {
    return await lastValueFrom(
      this.http.post<IPersonaOut>(`${this.baseUrl}/api/admin/personas`, persona, this.getHttpOptions())
    );
  }

  async updatePersona(id: number, update: IPersonaUpdate): Promise<IPersonaOut> {
    return await lastValueFrom(
      this.http.put<IPersonaOut>(`${this.baseUrl}/api/admin/personas/${id}`, update, this.getHttpOptions())
    );
  }

  async deletePersona(id: number): Promise<void> {
    await lastValueFrom(
      this.http.delete(`${this.baseUrl}/api/admin/personas/${id}`, this.getHttpOptions())
    );
  }

  // Skills of the agents (docs/skills.md)

  async getAdminSkills(): Promise<ISkillOut[]> {
    return await lastValueFrom(this.http.get<ISkillOut[]>(`${this.baseUrl}/api/admin/skills`, this.getHttpOptions()));
  }

  async createSkill(skill: ISkillCreate): Promise<ISkillOut> {
    return await lastValueFrom(
      this.http.post<ISkillOut>(`${this.baseUrl}/api/admin/skills`, skill, this.getHttpOptions())
    );
  }

  /** A new name is also changed in the agents that have the skill. */
  async updateSkill(id: number, update: ISkillUpdate): Promise<ISkillOut> {
    return await lastValueFrom(
      this.http.put<ISkillOut>(`${this.baseUrl}/api/admin/skills/${id}`, update, this.getHttpOptions())
    );
  }

  /** Also takes the skill off the agents that have it. */
  async deleteSkill(id: number): Promise<void> {
    await lastValueFrom(this.http.delete(`${this.baseUrl}/api/admin/skills/${id}`, this.getHttpOptions()));
  }

  /** One SKILL.md file; an existing name is a 409 unless replace is set. */
  async importSkill(text: string, replace: boolean): Promise<ISkillImportResult> {
    return await lastValueFrom(
      this.http.post<ISkillImportResult>(`${this.baseUrl}/api/admin/skills/import`, { text, replace },
                                         this.getHttpOptions())
    );
  }

  /** The skill as a SKILL.md file. */
  async exportSkill(id: number): Promise<string> {
    return await lastValueFrom(
      this.http.get(`${this.baseUrl}/api/admin/skills/${id}/export`, { ...this.getHttpOptions(), responseType: 'text' })
    );
  }

  /** The tool groups agents can use, and whether the server offers them. */
  async getAdminTools(): Promise<IToolStatus[]> {
    return await lastValueFrom(
      this.http.get<IToolStatus[]>(`${this.baseUrl}/api/admin/tools`, this.getHttpOptions())
    );
  }

  /** The catalog file. */
  async exportCatalog(): Promise<ICatalogFile> {
    return await lastValueFrom(
      this.http.get<ICatalogFile>(`${this.baseUrl}/api/admin/catalog/export`, this.getHttpOptions())
    );
  }

  /** Upserts models and personas by name; never deletes. Provider entries are skipped. */
  async importCatalog(file: ICatalogFile): Promise<IImportResult> {
    return await lastValueFrom(
      this.http.post<IImportResult>(`${this.baseUrl}/api/admin/catalog/import`, file, this.getHttpOptions())
    );
  }

  // MCP servers (docs/mcp.md): signed-in users (guests get 403 everywhere except the config)

  /** What the server's configuration allows (MCP on, users' own servers, stdio, encryption). */
  async getMcpConfig(): Promise<IMcpConfig> {
    return await lastValueFrom(this.http.get<IMcpConfig>(`${this.baseUrl}/api/mcp/config`, this.getHttpOptions()));
  }

  /** The user's own servers, and the agents' servers with OAuth sign-in. */
  async getMcpServers(): Promise<IMcpServerList> {
    return await lastValueFrom(this.http.get<IMcpServerList>(`${this.baseUrl}/api/mcp/servers`, this.getHttpOptions()));
  }

  async createMcpServer(server: IMcpServerCreate): Promise<IMcpServerOut> {
    return await lastValueFrom(
      this.http.post<IMcpServerOut>(`${this.baseUrl}/api/mcp/servers`, server, this.getHttpOptions())
    );
  }

  async updateMcpServer(id: number, update: IMcpServerUpdate): Promise<IMcpServerOut> {
    return await lastValueFrom(
      this.http.put<IMcpServerOut>(`${this.baseUrl}/api/mcp/servers/${id}`, update, this.getHttpOptions())
    );
  }

  async deleteMcpServer(id: number): Promise<void> {
    await lastValueFrom(this.http.delete(`${this.baseUrl}/api/mcp/servers/${id}`, this.getHttpOptions()));
  }

  /** Connects as the current user and lists the tools (own servers, shared OAuth servers, any admin server for admins). */
  async testMcpServer(id: number): Promise<IMcpTestResult> {
    return await lastValueFrom(
      this.http.post<IMcpTestResult>(`${this.baseUrl}/api/mcp/servers/${id}/test`, {}, this.getHttpOptions())
    );
  }

  /** Starts the OAuth sign-in; the browser then goes to the authorization URL. */
  async connectMcpServer(id: number): Promise<IMcpConnectResult> {
    return await lastValueFrom(
      this.http.post<IMcpConnectResult>(`${this.baseUrl}/api/mcp/servers/${id}/connect`, {}, this.getHttpOptions())
    );
  }

  /** Signs out of an OAuth server (deletes the user's tokens). */
  async disconnectMcpServer(id: number): Promise<void> {
    await lastValueFrom(this.http.delete(`${this.baseUrl}/api/mcp/servers/${id}/connection`, this.getHttpOptions()));
  }

  /**
   * Answers a server's question to the user (elicitation) while its tool runs: the form's values
   * with accept in form mode; `remember` with accept of a plain confirmation accepts the server's
   * confirmations without asking from now on. 404 when the question is no longer open, 400 for
   * values that don't fit.
   */
  async answerMcpElicitation(id: string, action: McpElicitationAction, content?: Record<string, unknown>,
                             remember?: McpAutoAcceptScope | null): Promise<void> {
    await lastValueFrom(this.http.post(`${this.baseUrl}/api/mcp/elicitations/${encodeURIComponent(id)}`,
      { action, content: content ?? null, remember: remember ?? null }, this.getHttpOptions()));
  }

  /** Accept a server's confirmations without asking in every conversation, or stop (own and agents' servers). */
  async setMcpAutoAccept(id: number, enabled: boolean): Promise<void> {
    await lastValueFrom(this.http.put(`${this.baseUrl}/api/mcp/servers/${id}/auto-accept`, { enabled },
      this.getHttpOptions()));
  }

  // MCP servers of the agents: admin endpoints (403 for everyone else)

  async getAdminMcpServers(): Promise<IMcpServerOut[]> {
    return await lastValueFrom(
      this.http.get<IMcpServerOut[]>(`${this.baseUrl}/api/admin/mcp-servers`, this.getHttpOptions())
    );
  }

  async createAdminMcpServer(server: IMcpServerCreate): Promise<IMcpServerOut> {
    return await lastValueFrom(
      this.http.post<IMcpServerOut>(`${this.baseUrl}/api/admin/mcp-servers`, server, this.getHttpOptions())
    );
  }

  async updateAdminMcpServer(id: number, update: IMcpServerUpdate): Promise<IMcpServerOut> {
    return await lastValueFrom(
      this.http.put<IMcpServerOut>(`${this.baseUrl}/api/admin/mcp-servers/${id}`, update, this.getHttpOptions())
    );
  }

  async deleteAdminMcpServer(id: number): Promise<void> {
    await lastValueFrom(this.http.delete(`${this.baseUrl}/api/admin/mcp-servers/${id}`, this.getHttpOptions()));
  }

  // Knowledge base (signed-in users; backend/api/knowledge_base.py)

  private kbNoteUrl(slug: string): string {
    return `${this.baseUrl}/api/kb/notes/${encodeURIComponent(slug)}`;
  }

  /** The request options of a knowledge base: vault 0 (the shared one) is the default and isn't sent. */
  private kbOptions(vault: number, params: Record<string, string> = {}) {
    return { ...this.getHttpOptions(), params: vault ? { ...params, vault: String(vault) } : params };
  }

  /** The user's knowledge bases: the shared one first, then the agents' own ones. */
  async getKBVaults(): Promise<IKBVault[]> {
    return await lastValueFrom(this.http.get<IKBVault[]>(`${this.baseUrl}/api/kb/vaults`, this.getHttpOptions()));
  }

  /** The memory of a knowledge base and how full it is. */
  async getKBMemory(vault = 0): Promise<IKBMemory> {
    return await lastValueFrom(this.http.get<IKBMemory>(`${this.baseUrl}/api/kb/memory`, this.kbOptions(vault)));
  }

  /** Review a conversation for its agent's memory now (as happens once it has been quiet for a while). */
  async reviewConversationMemory(conversationId: string): Promise<IKBReviewResult> {
    return await lastValueFrom(
      this.http.post<IKBReviewResult>(`${this.baseUrl}/api/kb/review`, { conversationId }, this.getHttpOptions())
    );
  }

  /** The notes with a status, most recently updated first, with the tags in use and the counts. */
  async getKBNotes(status: NoteStatus, tag: string | null = null, vault = 0): Promise<IKBNoteList> {
    const params: Record<string, string> = { status };
    if (tag) params['tag'] = tag;
    return await lastValueFrom(
      this.http.get<IKBNoteList>(`${this.baseUrl}/api/kb/notes`, this.kbOptions(vault, params))
    );
  }

  async searchKBNotes(query: string, status: NoteStatus, vault = 0): Promise<IKBSearchHit[]> {
    return await lastValueFrom(
      this.http.get<IKBSearchHit[]>(`${this.baseUrl}/api/kb/search`, this.kbOptions(vault, { q: query, status }))
    );
  }

  async getKBNote(slug: string, vault = 0): Promise<IKBNote> {
    return await lastValueFrom(this.http.get<IKBNote>(this.kbNoteUrl(slug), this.kbOptions(vault)));
  }

  async createKBNote(note: IKBNoteWrite, vault = 0): Promise<IKBNote> {
    return await lastValueFrom(
      this.http.post<IKBNote>(`${this.baseUrl}/api/kb/notes`, note, this.kbOptions(vault))
    );
  }

  /** Replaces all fields; 409 with code "conflict" if the note changed since baseVersion. */
  async updateKBNote(slug: string, note: IKBNoteUpdate, vault = 0): Promise<IKBNote> {
    return await lastValueFrom(this.http.put<IKBNote>(this.kbNoteUrl(slug), note, this.kbOptions(vault)));
  }

  async archiveKBNote(slug: string, vault = 0): Promise<IKBNote> {
    return await lastValueFrom(
      this.http.post<IKBNote>(`${this.kbNoteUrl(slug)}/archive`, {}, this.kbOptions(vault))
    );
  }

  async restoreKBNote(slug: string, vault = 0): Promise<IKBNote> {
    return await lastValueFrom(
      this.http.post<IKBNote>(`${this.kbNoteUrl(slug)}/restore`, {}, this.kbOptions(vault))
    );
  }

  /** Deletes a note for good, with all its versions. */
  async deleteKBNote(slug: string, vault = 0): Promise<void> {
    await lastValueFrom(this.http.delete<void>(this.kbNoteUrl(slug), this.kbOptions(vault)));
  }

  async getKBRevision(slug: string, revisionId: number, vault = 0): Promise<IKBRevision> {
    return await lastValueFrom(
      this.http.get<IKBRevision>(`${this.kbNoteUrl(slug)}/revisions/${revisionId}`, this.kbOptions(vault))
    );
  }

  /** Makes an earlier version the current one (as a new version). */
  async restoreKBRevision(slug: string, revisionId: number, baseVersion: number, vault = 0): Promise<IKBNote> {
    return await lastValueFrom(
      this.http.post<IKBNote>(`${this.kbNoteUrl(slug)}/revisions/${revisionId}/restore`, { baseVersion },
        this.kbOptions(vault))
    );
  }

  /**
   * The files of notes that the answers of a conversation can place in their text: those of the
   * knowledge base its agent uses, and of the ones its earlier messages were written with.
   */
  async getKBFilesOfConversation(conversationId: string): Promise<IKBFile[]> {
    return await lastValueFrom(
      this.http.get<IKBFile[]>(`${this.baseUrl}/api/kb/files`, { ...this.getHttpOptions(), params: { conversationId } })
    );
  }

  /** Takes a file away from the note that keeps it (deleted, unless a conversation still has it); the note as it is then. */
  async removeKBNoteFile(slug: string, name: string, vault = 0): Promise<IKBNote> {
    return await lastValueFrom(
      this.http.delete<IKBNote>(`${this.kbNoteUrl(slug)}/files/${encodeURIComponent(name)}`, this.kbOptions(vault))
    );
  }

  /** All notes as a zip that opens as an Obsidian vault, with the times in the time zone (e.g. Europe/Berlin). */
  async exportKnowledgeBase(timeZone: string | null, vault = 0): Promise<Blob> {
    const params: Record<string, string> = timeZone ? { tz: timeZone } : {};
    return await lastValueFrom(
      this.http.get(`${this.baseUrl}/api/kb/export`, { ...this.kbOptions(vault, params), responseType: 'blob' })
    );
  }

}
