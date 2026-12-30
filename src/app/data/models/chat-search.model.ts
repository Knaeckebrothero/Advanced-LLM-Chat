/** A message that matches a search (docs/chat_search.md). */
export interface IChatSearchHit {
  messageId: number;
  role: 'user' | 'assistant' | 'system';
  snippet: string;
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
