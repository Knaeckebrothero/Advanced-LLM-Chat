/** A message that matches a search (docs/chat_search.md). */
export interface IChatSearchHit {
  messageId: number;
  role: 'user' | 'assistant' | 'system';
  snippet: string;
  // Not shown now (docs/answer_versions.md): the version it is in, or behind
  version?: number | null;
  // The match is in another version of the message itself: the one to show for it
  position?: number | null;
}

/** A chat with messages that match a search: some of them, newest first, and how many there are. */
export interface IChatSearchConversation {
  id: string;
  name: string;
  matches: number;
  hits: IChatSearchHit[];
}

/** GET /api/conversations/search: the chats by their newest match; more: there are further ones. */
export interface IChatSearchResult {
  conversations: IChatSearchConversation[];
  more: boolean;
}

/** A message to show in its conversation, with the words it was searched for (marked in it). */
export interface IMessageToShow {
  conversationId: string;
  messageId: number;
  terms: string[];
}
