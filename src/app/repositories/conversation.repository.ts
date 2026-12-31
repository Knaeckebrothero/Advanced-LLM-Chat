import { Injectable } from '@angular/core';
import { BehaviorSubject, Observable, from, of } from 'rxjs';
import { map, catchError } from 'rxjs/operators';
import { BaseRepository, SyncResult } from './base.repository';
import { DBService } from '../data/db.service';
import { ApiService } from '../services/api.service';
import { Conversation } from '../data/objects/conversation';
import { Message } from '../data/objects/message';
import { IConversationSelection } from '../data/models/catalog.model';
import { IConversationFile } from '../data/models/api.model';
import { MessageRepository } from './message.repository';

// Import from db-schema instead of defining here
import { ConversationSyncMetadata } from '../data/db-schema';

/**
 * The ids of the messages the server deleted since the last sync: the ones it had then
 * (`knownIds`, its newest messages at that time) and doesn't return now, although they are not
 * older than what it returns (a message that only moved out of the newest ones is still there).
 * A message the server never had (not sent, or an answer stopped before the server stored it)
 * is not among the known ids, so it stays in this browser.
 */
export function removedOnServer(knownIds: number[], serverMessages: Message[]): number[] {
  const serverIds = new Set(serverMessages.map(m => m.id));
  const oldestId = serverMessages.reduce((oldest, m) => Math.min(oldest, m.id), Number.POSITIVE_INFINITY);
  return knownIds.filter(id => !serverIds.has(id) && (serverMessages.length === 0 || id > oldestId));
}

/**
 * The ids of the messages in this browser that the server no longer shows: the ones after the
 * message it names before its oldest one (`previous`) that it didn't return. They were deleted,
 * or follow a version of a message that isn't shown any more (docs/answer_versions.md). Without
 * `previous` (an older server) nothing is known. What only this browser has stays: messages that
 * were not sent, and an answer that an older version of the app stopped (it has no usage, and the
 * server never named it), unless it follows a message whose versions have messages of their own.
 */
export function notShownOnServer(knownIds: number[], serverMessages: Message[], local: Message[]): number[] {
  const previous = serverMessages[0]?.metadata.previous;
  if (previous === undefined) return [];
  const serverIds = new Set(serverMessages.map(m => m.id));
  const known = new Set(knownIds);
  const firstFork = serverMessages.find(m => m.alternatives?.tails)?.id ?? Number.POSITIVE_INFINITY;
  return local
    .filter(m => !m.isLocal && m.id > (previous?.id ?? 0) && !serverIds.has(m.id))
    .filter(m => !m.isAgent() || !!m.content.usage || known.has(m.id) || m.id > firstFork)
    .map(m => m.id);
}

/**
 * What to store in this browser for a message the server returned: the server's copy, or null
 * if the browser's copy says the same (nothing is written then, so the chat doesn't render it
 * again). The server's copy keeps what only this browser has of an attachment: a voice
 * message's audio for offline playback and its transcript.
 */
export function mergeServerMessage(server: Message, local: Message | undefined): Message | null {
  if (!local) {
    return server;
  }
  if (serverView(local) === serverView(server)) {
    return null;
  }
  if (server.isText() && local.isText() && server.attachments && local.attachments) {
    for (const serverAttachment of server.attachments) {
      const localAttachment = local.attachments.find(a => a.id === serverAttachment.id);
      if (localAttachment?.base64Data && !serverAttachment.base64Data) {
        serverAttachment.base64Data = localAttachment.base64Data;
      }
      if (localAttachment?.transcript && !serverAttachment.transcript) {
        serverAttachment.transcript = localAttachment.transcript;
      }
    }
  }
  return server;
}

/** What the server stores of a message, as one string: equal for two copies that say the same. */
function serverView(message: Message): string {
  const content = message.content as any;
  const view: Record<string, unknown> = {
    roleName: message.roleName,
    time: message.time.getTime(),
    version: message.version ?? 1,
    rating: message.rating ?? null,
    alternatives: message.alternatives,
    type: content.type,
    text: content.content ?? '',
    modelId: content.modelId ?? null,
    modelName: content.modelName ?? null,
    usage: content.usage ?? null,
    instruction: content.instruction ?? null
  };
  if (content.type === 'agent') {
    view['steps'] = content.steps ?? [];
    view['status'] = content.status;
    view['error'] = content.error ?? null;
  } else {
    view['attachments'] = (content.attachments ?? []).map((a: { id: string }) => a.id);
  }
  return stableStringify(view);
}

/** JSON with the keys of every object in order: the server stores JSON with its own key order. */
function stableStringify(value: unknown): string {
  return JSON.stringify(value, (_key, item) => {
    if (item && typeof item === 'object' && !Array.isArray(item)) {
      return Object.keys(item).sort().reduce((sorted: Record<string, unknown>, key) => {
        // null and a missing key mean the same in a step's or a usage's fields
        if (item[key] !== null && item[key] !== undefined) {
          sorted[key] = item[key];
        }
        return sorted;
      }, {});
    }
    return item;
  });
}

/** How many pages of 50 a sync fetches to join the messages this browser has. */
const MAX_JOINING_PAGES = 10;

@Injectable({
  providedIn: 'root'
})
export class ConversationRepository extends BaseRepository<Conversation> {
  private syncMetadata = new Map<string, ConversationSyncMetadata>();
  private activeSyncs = new Map<string, Promise<boolean>>();
  
  constructor(
    dbService: DBService,
    apiService: ApiService,
    private messageRepository: MessageRepository
  ) {
    super(dbService, apiService);
    this.loadConversations();
    this.loadSyncMetadata();
  }

  getAll(): Observable<Conversation[]> {
    return this.cache$.asObservable();
  }

  getById(id: string): Observable<Conversation | null> {
    return this.cache$.pipe(
      map(conversations => conversations.find(c => c.id === id) || null)
    );
  }

  async save(conversation: Conversation): Promise<Conversation> {
    try {
      // Use updateConversation instead of addConversation to handle existing conversations
      await this.dbService.updateConversation(conversation);
      
      const conversations = this.cache$.getValue();
      const index = conversations.findIndex(c => c.id === conversation.id);
      
      if (index >= 0) {
        conversations[index] = conversation;
      } else {
        conversations.push(conversation);
      }
      
      this.updateCache([...conversations]);
      return conversation;
    } catch (error) {
      console.error('Failed to save conversation:', error);
      throw error;
    }
  }

  /**
   * Save a conversation returned by the backend (rename, title generation). If the response
   * leaves out the model fields, the local selection is kept.
   */
  async saveFromServer(conversation: Conversation): Promise<Conversation> {
    this.keepLocalState(conversation);
    return this.save(conversation);
  }

  /**
   * A message the server stored (its id is the server's clock): the conversation moves up in
   * the sidebar right away, before the next sync brings the server's lastMessageAt.
   */
  async recordMessage(conversationId: string, messageId: number): Promise<void> {
    const conversation = this.cache$.getValue().find(c => c.id === conversationId);
    if (conversation?.recordMessage(messageId)) {
      await this.save(conversation);
    }
  }

  /**
   * Keep what the local copy knows better than a conversation the backend returned: a later
   * newest message (the response may have been written before it), and the selection if the
   * response leaves out the model fields or it still has to be sent.
   */
  private keepLocalState(incoming: Conversation): void {
    const local = this.cache$.getValue().find(c => c.id === incoming.id);
    if (!local) return;
    incoming.mergeLastMessageAt(local.lastMessageAt);
    if (local.hiddenPending || incoming.hidden === undefined) {
      incoming.hidden = local.hidden;
      incoming.hiddenBy = local.hiddenBy;
      incoming.hiddenPending = local.hiddenPending;
    }
    if (local.selectionPending || (incoming.modelId === undefined && incoming.personaId === undefined)) {
      incoming.modelId = local.modelId;
      incoming.personaId = local.personaId;
      incoming.personaValues = local.personaValues;
      incoming.selectionPending = local.selectionPending;
    }
  }

  /** A conversation with all its messages as a conversation file (the backend has all of them). */
  exportConversation(id: string): Promise<IConversationFile> {
    return this.apiService.exportConversation(id);
  }

  /** Imports a conversation file as a new conversation; its messages load when it opens. */
  async importConversation(file: IConversationFile): Promise<Conversation> {
    const conversation = await this.apiService.importConversation(file);
    return this.save(conversation);
  }

  async updateConversation(id: string, name: string): Promise<Conversation> {
    try {
      // Call API to update conversation on backend
      const local = this.cache$.getValue().find(c => c.id === id);
      const knownSelection = local && local.modelId !== undefined ? local.selection : undefined;
      const updatedConversation = await this.apiService.updateConversationName(id, name, knownSelection);
      this.keepLocalState(updatedConversation);
      
      // Update local database
      await this.dbService.updateConversation(updatedConversation);
      
      // Update cache
      const conversations = this.cache$.getValue();
      const index = conversations.findIndex(c => c.id === id);
      if (index >= 0) {
        conversations[index] = updatedConversation;
        this.updateCache([...conversations]);
      }
      
      return updatedConversation;
    } catch (error) {
      console.error('Failed to update conversation:', error);
      throw error;
    }
  }

  /**
   * Change a conversation's model and/or persona: saved locally first, then sent to the backend.
   * If the backend can't be reached, the change is marked pending and sent with the next sync.
   */
  async updateSelection(id: string, changes: Partial<IConversationSelection>): Promise<Conversation | null> {
    const conversation = this.cache$.getValue().find(c => c.id === id)
      ?? await this.dbService.getConversation(id);
    if (!conversation) return null;

    if (changes.modelId !== undefined) conversation.modelId = changes.modelId;
    if (changes.personaId !== undefined) conversation.personaId = changes.personaId;
    if (changes.personaValues !== undefined) conversation.personaValues = changes.personaValues;
    conversation.selectionPending = true;
    await this.save(conversation);

    await this.pushSelection(conversation);
    return conversation;
  }

  /**
   * Hide a conversation or unhide it: saved locally first, so a device
   * that is in family mode hides it at once, then sent to the backend (with the next sync if
   * it can't be reached now).
   */
  async setHidden(id: string, hidden: boolean): Promise<Conversation | null> {
    const conversation = this.cache$.getValue().find(c => c.id === id)
      ?? await this.dbService.getConversation(id);
    if (!conversation) return null;
    conversation.hidden = hidden;
    conversation.hiddenBy = 'user';  // The user's decision: agents leave it alone from now on
    conversation.hiddenPending = true;
    await this.save(conversation);
    await this.pushHidden(conversation);
    return conversation;
  }

  /** An agent marked a conversation (or took its mark back) while answering; the server has it already. */
  async applyAgentHidden(id: string, hidden: boolean): Promise<Conversation | null> {
    const conversation = this.cache$.getValue().find(c => c.id === id)
      ?? await this.dbService.getConversation(id);
    if (!conversation || conversation.hiddenPending) return null;
    conversation.hidden = hidden;
    conversation.hiddenBy = 'agent';
    await this.save(conversation);
    return conversation;
  }

  private async pushHidden(conversation: Conversation): Promise<boolean> {
    try {
      await this.apiService.updateConversationHidden(conversation.id, conversation.name, !!conversation.hidden);
      conversation.hiddenPending = false;
      await this.save(conversation);
      return true;
    } catch (error) {
      console.warn(`Could not send the hidden mark of conversation ${conversation.id}, will retry:`, error);
      return false;
    }
  }

  /** Send a conversation's selection to the backend; clears the pending flag on success. */
  private async pushSelection(conversation: Conversation): Promise<boolean> {
    try {
      await this.apiService.updateConversationSelection(conversation.id, conversation.name, conversation.selection);
      // A backend without the catalog accepts the request without storing the fields;
      // the selection then stays local, there is nothing to retry.
      conversation.selectionPending = false;
      await this.save(conversation);
      return true;
    } catch (error) {
      console.warn(`Could not send the model selection of conversation ${conversation.id}, will retry:`, error);
      return false;
    }
  }

  /**
   * Take the model, the persona and the hidden mark from the server's copy of a conversation, or
   * send ours if they changed offline. Returns true when the local conversation was changed.
   */
  private async mergeSelection(localConv: Conversation, serverConv: Conversation): Promise<boolean> {
    let hiddenChanged = false;
    if (localConv.hiddenPending) {
      await this.pushHidden(localConv);
    } else if (serverConv.hidden !== undefined
               && (serverConv.hidden !== localConv.hidden || (serverConv.hiddenBy ?? null) !== (localConv.hiddenBy ?? null))) {
      localConv.hidden = serverConv.hidden;
      localConv.hiddenBy = serverConv.hiddenBy ?? null;
      hiddenChanged = true;
    }
    return await this.mergeModelSelection(localConv, serverConv) || hiddenChanged;
  }

  private async mergeModelSelection(localConv: Conversation, serverConv: Conversation): Promise<boolean> {
    if (localConv.selectionPending) {
      await this.pushSelection(localConv);
      return false;
    }

    // undefined: the backend doesn't know the fields (no catalog yet)
    if (serverConv.modelId === undefined && serverConv.personaId === undefined && serverConv.personaValues === undefined) {
      return false;
    }

    const server = serverConv.selection;
    const local = localConv.selection;
    const changed = server.modelId !== local.modelId ||
      server.personaId !== local.personaId ||
      JSON.stringify(server.personaValues) !== JSON.stringify(local.personaValues);
    if (!changed) return false;

    localConv.modelId = server.modelId;
    localConv.personaId = server.personaId;
    localConv.personaValues = server.personaValues;
    return true;
  }

  /**
   * Delete a conversation. Its side chats (docs/side_chats.md) are kept as conversations of their
   * own (the server copies the messages they need into them; they come with their next sync), or
   * deleted with it.
   */
  async delete(id: string, sideChats: 'keep' | 'delete' = 'keep'): Promise<void> {
    try {
      // Call API to delete conversation on backend
      await this.apiService.deleteConversation(id, sideChats);

      const sides = this.cache$.getValue().filter(c => c.sideChat && c.parentId === id);
      for (const side of sides) {
        if (sideChats === 'delete') {
          await this.removeLocally(side.id);
        } else {
          side.sideChat = false;
          await this.save(side);
          this.syncMetadata.delete(side.id);
          await this.dbService.deleteSyncMetadata(side.id);
        }
      }
      await this.removeLocally(id);
    } catch (error) {
      console.error('Failed to delete conversation:', error);
      throw error;
    }
  }

  /** A conversation leaves this browser: with its messages and sync metadata. */
  private async removeLocally(id: string): Promise<void> {
    // Use transactional delete to remove conversation and all messages atomically from local DB
    await this.dbService.deleteConversationWithMessages(id);
    this.updateCache(this.cache$.getValue().filter(c => c.id !== id));
    // Delete sync metadata from memory and database
    this.syncMetadata.delete(id);
    await this.dbService.deleteSyncMetadata(id);
  }

  /**
   * Make a side chat a conversation of its own (docs/side_chats.md). The server copies the
   * messages and files it needs into it; they come with its sync, which runs now.
   */
  async promote(id: string): Promise<Conversation> {
    const conversation = await this.saveFromServer(await this.apiService.promoteSideChat(id));
    this.syncMetadata.delete(id);
    await this.dbService.deleteSyncMetadata(id);
    this.syncConversation(id).catch(console.error);
    return conversation;
  }

  async computeHash(conversations: Conversation[]): Promise<string> {
    const data = conversations
      .map(c => ({
        id: c.id,
        name: c.name,
        participants: c.participants,
        updatedAt: c.updatedAt
      }))
      .sort((a, b) => new Date(a.updatedAt).getTime() - new Date(b.updatedAt).getTime());
    
    return this.computeHashFromString(JSON.stringify(data));
  }

  async sync(): Promise<SyncResult> {
    return this.syncRecent(5);
  }

  /**
   * Sync the most recent N conversations with message caching
   */
  async syncRecent(count: number, messageLimit: number = 20): Promise<SyncResult> {
    this.isSyncing$.next(true);
    
    try {
      const serverConversations = await this.apiService.getConversations();
      
      if (serverConversations.length === 0) {
        return {
          success: true,
          itemsUpdated: 0
        };
      }
      
      // The N with the newest messages
      const recentConversations = [...serverConversations]
        .sort(Conversation.compareByActivity)
        .slice(0, count);
      
      let itemsUpdated = 0;
      
      for (const serverConv of recentConversations) {
        const updated = await this.syncConversation(serverConv.id, messageLimit);
        if (updated) itemsUpdated++;
      }
      
      // Update local conversation list
      await this.mergeServerConversations(serverConversations);
      
      this.lastSyncTime = new Date();
      
      return {
        success: true,
        itemsUpdated
      };
    } catch (error) {
      console.error('Conversation sync failed:', error);
      return {
        success: false,
        itemsUpdated: 0,
        errors: [error instanceof Error ? error.message : 'Unknown error']
      };
    } finally {
      this.isSyncing$.next(false);
    }
  }

  /**
   * Sync a specific conversation with smart caching
   * @param conversationId - The conversation to sync
   * @param messageLimit - Number of recent messages to keep in cache (default: 20)
   */
  async syncConversation(conversationId: string, messageLimit: number = 20): Promise<boolean> {
    // Check if sync is already in progress for this conversation
    const existingSync = this.activeSyncs.get(conversationId);
    if (existingSync) {
      console.log(`Sync already in progress for conversation ${conversationId}, waiting...`);
      return existingSync;
    }

    // Create sync promise and store it
    const syncPromise = this.performSync(conversationId, messageLimit);
    this.activeSyncs.set(conversationId, syncPromise);

    try {
      const result = await syncPromise;
      return result;
    } finally {
      // Clean up after sync completes
      this.activeSyncs.delete(conversationId);
    }
  }

  /**
   * Bring a conversation in this browser up to what the server has: its model, agent and marks,
   * and its newest messages, merged by id.
   *
   * It asks for the newest messages every time, not for "the ones after my newest": an answer
   * carries the second its generation started in (the same as the message it answers) and is
   * stored only when it is complete, so a browser that synced in between never got it.
   * Merging by id also brings what another device edited, and removes what it deleted.
   */
  private async performSync(conversationId: string, messageLimit: number): Promise<boolean> {
    const metadata = this.syncMetadata.get(conversationId);

    // Skip sync if we just sent a message (within last 5 seconds)
    if (metadata?.lastMessageSent) {
      const timeSinceLastMessage = Date.now() - metadata.lastMessageSent.getTime();
      if (timeSinceLastMessage < 5000) {
        console.log(`Skipping sync for ${conversationId} - message sent ${timeSinceLastMessage}ms ago`);
        return false;
      }
    }

    try {
      const serverConversations = await this.apiService.getConversations();
      const serverConv = serverConversations.find(c => c.id === conversationId);
      if (!serverConv) {
        return false;
      }

      // A conversation this browser doesn't have yet (started on another device)
      let localConv = await this.dbService.getConversation(conversationId);
      if (!localConv) {
        localConv = Conversation.fromApiResponse(serverConv);
        await this.dbService.addConversation(localConv);
      }

      // Model and persona may have been switched, messages written on another device, a side chat made a conversation
      const selectionChanged = await this.mergeSelection(localConv, serverConv);
      const forkChanged = localConv.mergeFork(serverConv);
      if (localConv.mergeLastMessageAt(serverConv.lastMessageAt) || selectionChanged || forkChanged) {
        await this.save(localConv);
      }

      const changed = await this.mergeMessages(conversationId, messageLimit);
      if (changed === null) {
        console.log(`Skipping the merge for ${conversationId} - messages changed here meanwhile`);
        return false;
      }
      if (changed) {
        await this.updateConversationExpiration(conversationId, true);
      }
      return changed;
    } catch (error) {
      // Nothing was written: the merge is one transaction
      console.error(`Failed to sync conversation ${conversationId}:`, error);
      return false;
    }
  }

  /**
   * Show what the server shows of a conversation now, right after this browser had it change which
   * messages that are (another version of a message, docs/answer_versions.md). Throws when the
   * server can't be asked: the chat then shows what it did until the next sync.
   */
  async refreshMessages(conversationId: string): Promise<void> {
    // A message may be changed here while the server is asked: its answer is older then
    for (let attempt = 0; attempt < 3; attempt++) {
      if (await this.mergeMessages(conversationId, 20) !== null) return;
    }
  }

  /**
   * Merge the server's newest messages into this browser's, in one transaction, so that a message's
   * version and the messages after it change together.
   * @returns whether anything was written; null if a message was changed here while the server was
   *   asked: that is newer than its answer, which would put back a deleted message or an old text
   */
  private async mergeMessages(conversationId: string, messageLimit: number): Promise<boolean | null> {
    const requestedAt = Math.max(Date.now(), this.messageRepository.lastLocalChange(conversationId) + 1);
    const local = (await this.dbService.getMessagesByConversationId(conversationId)).filter(m => !m.isLocal);
    const { messages, fits } = await this.fetchNewest(conversationId, messageLimit, local);
    if (this.messageRepository.changedLocallySince(conversationId, requestedAt)) {
      return null;
    }

    const known = this.syncMetadata.get(conversationId)?.serverMessageIds ?? [];
    const removedIds = new Set([...removedOnServer(known, messages), ...notShownOnServer(known, messages, local)]);
    if (!fits) {
      // Too far apart to fetch all in between: the older ones are loaded again when they are scrolled to
      local.filter(m => m.id < messages[0].id).forEach(m => removedIds.add(m.id));
    }
    const changed = await this.dbService.applyServerMessages(
      conversationId, messages, [...removedIds], mergeServerMessage
    );

    const updatedMetadata: ConversationSyncMetadata = {
      id: conversationId,
      lastSynced: new Date(),
      serverMessageIds: messages.map(m => m.id),
      expiresAt: this.calculateExpirationDate(),
      // Read again: a message may have been sent while the request ran
      lastMessageSent: this.syncMetadata.get(conversationId)?.lastMessageSent
    };
    this.syncMetadata.set(conversationId, updatedMetadata);
    await this.dbService.saveSyncMetadata(updatedMetadata);

    if (changed) {
      await this.messageRepository.refreshConversationCache(conversationId);
    }
    return changed;
  }

  /**
   * The server's newest messages, and the pages before them until they join the older ones this
   * browser has: until the message before them is here, in the version the server has. So there is
   * no gap, and no older message of a version that isn't shown any more.
   * @returns the messages, oldest first; fits: whether they join (or there is nothing older here)
   */
  private async fetchNewest(
    conversationId: string, count: number, local: Message[]
  ): Promise<{ messages: Message[]; fits: boolean }> {
    const versions = new Map(local.map(m => [m.id, m.version ?? 1]));
    let messages = await this.apiService.getConversationMessages(conversationId, count);
    for (let page = 0; ; page++) {
      const first = messages[0];
      const previous = first?.metadata.previous;
      if (!previous || versions.get(previous.id) === previous.version || !local.some(m => m.id < first.id)) {
        return { messages, fits: true };
      }
      if (page === MAX_JOINING_PAGES) {
        return { messages, fits: false };
      }
      const older = await this.apiService.getConversationMessages(conversationId, 50, first.id);
      if (!older.length) return { messages, fits: true };
      messages = [...older, ...messages];
    }
  }

  /**
   * Merge server conversations with local ones
   */
  private async mergeServerConversations(serverConversations: any[]): Promise<void> {
    const localConversations = await this.dbService.getAllConversations();
    const localConvMap = new Map(localConversations.map(c => [c.id, c]));
    
    const merged: Conversation[] = [];
    
    // Add or update conversations from server
    for (const serverConv of serverConversations) {
      const localConv = localConvMap.get(serverConv.id);
      
      if (!localConv) {
        // New conversation from server
        const newConv = Conversation.fromApiResponse(serverConv);
        try {
          await this.dbService.addConversation(newConv);
          merged.push(newConv);
        } catch (error) {
          // If it already exists (can happen during sync), try to get it
          const existingConv = await this.dbService.getConversation(newConv.id);
          if (existingConv) {
            merged.push(existingConv);
          } else {
            console.error(`Failed to add conversation ${newConv.id}:`, error);
          }
        }
      } else {
        // Existing conversation - only update timestamp if server has newer timestamp
        // This prevents updating just from viewing/syncing
        let changed = await this.mergeSelection(localConv, serverConv);
        // A side chat made a conversation of its own (docs/side_chats.md)
        if (localConv.mergeFork(serverConv)) {
          changed = true;
        }
        // Messages written on another device move it up
        if (localConv.mergeLastMessageAt(serverConv.lastMessageAt)) {
          changed = true;
        }
        if (serverConv.updatedAt && new Date(serverConv.updatedAt) > new Date(localConv.updatedAt)) {
          localConv.updatedAt = new Date(serverConv.updatedAt);
          changed = true;
        }
        if (changed) {
          await this.dbService.updateConversation(localConv);
        }
        merged.push(localConv);
      }
    }
    
    // Keep local-only conversations (not on server)
    for (const localConv of localConversations) {
      if (!serverConversations.some(s => s.id === localConv.id)) {
        merged.push(localConv);
      }
    }
    
    this.updateCache(merged);
  }

  /**
   * Load conversations from IndexedDB on startup
   */
  private async loadConversations(): Promise<void> {
    try {
      const conversations = await this.dbService.getAllConversations();
      this.updateCache(conversations);
    } catch (error) {
      console.error('Failed to load conversations:', error);
    }
  }

  /**
   * Load sync metadata from IndexedDB on startup
   */
  private async loadSyncMetadata(): Promise<void> {
    try {
      const metadataList = await this.dbService.getAllSyncMetadata();
      this.syncMetadata.clear();
      for (const metadata of metadataList) {
        this.syncMetadata.set(metadata.id, metadata);
      }
      console.log(`Loaded sync metadata for ${metadataList.length} conversations`);
    } catch (error) {
      console.error('Failed to load sync metadata:', error);
    }
  }

  /**
   * Clear all cached data
   * Used during logout to ensure clean state
   */
  clearCache(): void {
    this.updateCache([]);
    this.syncMetadata.clear();
    this.activeSyncs.clear();
    // Note: We don't clear persistent sync metadata here
    // It will be cleared when user data is cleared from DB
  }

  /**
   * Update conversation expiration date
   * @param updateTimestamp - Whether to update the updatedAt timestamp (only for actual changes)
   */
  private async updateConversationExpiration(conversationId: string, updateTimestamp: boolean = false): Promise<void> {
    const conversation = await this.dbService.getConversation(conversationId);
    if (conversation) {
      // Only update the updatedAt timestamp if there were actual changes
      if (updateTimestamp) {
        conversation.updatedAt = new Date();
      }
      // Always update in DB to persist any sync metadata changes
      await this.dbService.updateConversation(conversation);
    }
  }

  /**
   * Calculate expiration date (30 days from now)
   */
  private calculateExpirationDate(): Date {
    const expirationDate = new Date();
    expirationDate.setDate(expirationDate.getDate() + 30);
    return expirationDate;
  }

  /**
   * Clean up expired conversations
   */
  async cleanupExpiredConversations(): Promise<number> {
    const now = new Date();
    let deletedCount = 0;
    
    for (const [convId, metadata] of this.syncMetadata) {
      if (metadata.expiresAt && metadata.expiresAt < now) {
        await this.delete(convId);
        deletedCount++;
      }
    }
    
    return deletedCount;
  }

  /**
   * Load messages for a conversation with caching limit
   * This method is used by UI to load only recent messages into memory
   */
  async loadConversationMessages(conversationId: string, limit: number = 20): Promise<Message[]> {
    const conversation = await this.dbService.getConversation(conversationId);
    if (!conversation) return [];

    // Get latest messages directly from DB
    try {
      const messages = await this.dbService.getMessagesByConversationId(conversationId);
      if (messages !== undefined) {
        messages.sort(Message.compare);
        return [...messages.slice(-limit)];
      }
      return [];
    } catch (error) {
      console.error('Error getting messages:', error);
      return [];
    }
  }

  /**
   * The messages before a message, for scrolling up: the ones this browser has, and the page
   * before its oldest from the server once it has no more.
   * @param conversationId - The conversation ID
   * @param beforeId - The id of the oldest message the chat shows (the id is the order)
   * @param limit - Number of messages to load
   */
  async loadOlderMessages(
    conversationId: string,
    beforeId: number,
    limit: number = 20
  ): Promise<Message[]> {
    // The messages the server stored, oldest first (the ones only this browser has come last)
    const stored = (await this.dbService.getMessagesByConversationId(conversationId))
      .filter(msg => !msg.isLocal)
      .sort(Message.compare);

    const olderMessages = stored.filter(msg => msg.id < beforeId).slice(-limit);

    // If we found fewer messages than requested, try to fetch more from server
    if (olderMessages.length < limit && stored.length > 0) {
      const fetchedMore = await this.fetchOlderMessages(conversationId, stored[0].id);
      if (fetchedMore) {
        // Recursively call to get the newly fetched messages
        return this.loadOlderMessages(conversationId, beforeId, limit);
      }
    }

    return olderMessages;
  }

  /**
   * Have this browser get a message it may not have, and all after it, so that the chat can show
   * it without a gap (a search found it, docs/chat_search.md).
   * @returns whether the browser has it now; false if the message is gone, or without the server
   */
  async loadThrough(conversationId: string, messageId: number): Promise<boolean> {
    const storedIds = async () => (await this.dbService.getMessagesByConversationId(conversationId))
      .map(message => message.id);
    let ids = await storedIds();
    if (ids.includes(messageId)) return true;

    let loaded = false;
    const load = async (beforeId?: number): Promise<number[]> => {
      const page = await this.apiService.getConversationMessages(conversationId, 50, beforeId);
      if (page.length) {
        await this.dbService.applyServerMessages(conversationId, page, [], mergeServerMessage);
        loaded = true;
      }
      return page.map(message => message.id);
    };
    try {
      let oldest = ids.filter(id => id > 0).reduce((a, b) => Math.min(a, b), Number.POSITIVE_INFINITY);
      while (oldest > messageId) {
        const page = await load(Number.isFinite(oldest) ? oldest : undefined);
        if (!page.length) break;
        oldest = Math.min(...page);
      }
      ids = await storedIds();
      if (!ids.includes(messageId)) {
        // Older messages are here, but not this one: it is in a gap, after many messages on another device
        await load(messageId + 1);
        ids = await storedIds();
      }
    } catch (error) {
      console.error(`Failed to load the messages of ${conversationId} up to ${messageId}:`, error);
    }
    if (loaded) await this.messageRepository.refreshConversationCache(conversationId);
    return ids.includes(messageId);
  }

  /**
   * Mark that we just sent a message to prevent immediate re-sync
   */
  async markMessageSent(conversationId: string): Promise<void> {
    const metadata = this.syncMetadata.get(conversationId);
    const now = new Date();
    
    if (metadata) {
      metadata.lastMessageSent = now;
      await this.dbService.saveSyncMetadata(metadata);
    } else {
      const newMetadata: ConversationSyncMetadata = {
        id: conversationId,
        lastSynced: now,
        lastMessageSent: now
      };
      this.syncMetadata.set(conversationId, newMetadata);
      await this.dbService.saveSyncMetadata(newMetadata);
    }
  }

  /**
   * Fetch the page of messages before a message from the server (the user scrolled up to
   * messages this browser doesn't have).
   * @returns whether the server had any
   */
  private async fetchOlderMessages(conversationId: string, beforeId: number): Promise<boolean> {
    try {
      const messages = await this.apiService.getConversationMessages(conversationId, 20, beforeId);
      if (messages.length === 0) {
        return false;
      }

      await this.dbService.applyServerMessages(conversationId, messages, [], mergeServerMessage);

      // Refresh the message repository cache
      await this.messageRepository.refreshConversationCache(conversationId);

      return true;
    } catch (error) {
      console.error(`Failed to sync older messages for ${conversationId}:`, error);
      return false;
    }
  }
}