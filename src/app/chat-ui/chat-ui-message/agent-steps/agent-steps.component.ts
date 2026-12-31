import { Component, Input, Output, EventEmitter } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatTooltipModule } from '@angular/material/tooltip';
import { RouterModule } from '@angular/router';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { FileTileComponent } from '../../../components/file-tile/file-tile.component';
import { IAgentStep, AgentStepType, AgentStatus } from '../../../data/models/message.model';
import { IFileRef } from '../../../data/models/file.model';
import { stepFiles } from '../answer-files/answer-files.component';
import { AuthService } from '../../../auth/auth.service';
import { ChatStateService } from '../../../services/chat-state.service';
import { ElicitationCardComponent, elicitationOf } from './elicitation-card/elicitation-card.component';

// Id prefix of the step that shows the oldest messages being summarized (backend/api/messages.py)
const SUMMARY_STEP_PREFIX = 'summary-';

/**
 * Titles of the steps about an MCP server the answer couldn't use (backend/services/mcp, docs/mcp.md):
 * the backend sends them in English; a title may go on after them (e.g. with the server's name).
 */
const MCP_STEP_TITLES: Array<[string, string]> = [
  ['MCP server unavailable', 'message.steps.mcpUnavailable'],
  ['Sign-in needed', 'message.steps.mcpSignIn']
];

/** The steps of a story's builder (backend/services/tools/story_tools.py), whose page is in the user's language. */
const STORY_STEP_TITLES: Record<string, string> = {
  'Read the story': 'read', 'Write scenes': 'write', 'Edit a scene': 'edit', 'Change the story': 'change', 'Make the voices': 'voice',
  'The voices': 'cast', Listen: 'listen'
};

/** What a story's builder waits for, in the step that says how far it is (metadata.progress, the same file). */
const STORY_PROGRESS: Record<string, string> = { 'Scenes written': 'written', 'Voices made': 'voiced' };

interface StepProgress {
  what: string;
  done: number;
  of: number;
}

/** Before a tool's title in the step of its result (backend/llm/agent_loop.py). */
const RESULT_PREFIX = 'Result: ';

/** The link of such a step (constants: the template compares them between checks). */
export interface McpStepLink {
  label: string;
  icon: string;
}
/** The title of a server's question (backend/services/mcp/elicitation.py); ": <server name>" follows. */
const QUESTION_TITLE = 'Question';

const MCP_SIGN_IN_LINK: McpStepLink = { label: 'message.steps.mcpSignInLink', icon: 'login' };
const MCP_OPEN_LINK: McpStepLink = { label: 'message.steps.openMcp', icon: 'extension' };

@Component({
  selector: 'app-agent-steps',
  templateUrl: './agent-steps.component.html',
  styleUrls: ['./agent-steps.component.scss'],
  standalone: true,
  imports: [
    CommonModule, ElicitationCardComponent, FileTileComponent, MatExpansionModule, MatIconModule, MatProgressSpinnerModule,
    MatTooltipModule, RouterModule, TranslateModule
  ]
})
export class AgentStepsComponent {
  @Input() steps: IAgentStep[] = [];
  /** The message's images, which the preview steps through from a step's image that is opened. */
  @Input() gallery?: IFileRef[];
  @Input() status: AgentStatus = 'thinking';
  @Output() expandedChange = new EventEmitter<boolean>();

  isExpanded = false;

  constructor(private translate: TranslateService, private auth: AuthService, private chatState: ChatStateService) {}

  /** The past chat a tool's result read (chat_read, docs/past_chats.md), to open it. */
  chatOf(step: IAgentStep): string | null {
    const chat = step.type === 'tool_result' ? step.metadata?.['chat'] : null;
    return typeof chat === 'string' && chat ? chat : null;
  }

  /** Open that chat in the chat view (as the Knowledge base page opens the chat a note came from). */
  openChat(conversationId: string, event: Event): void {
    event.preventDefault();
    event.stopPropagation();  // In the step's header: don't toggle the step
    void this.chatState.loadConversation(conversationId);
  }

  /**
   * Get the current (most recent) step
   */
  get currentStep(): IAgentStep | null {
    return this.steps.length > 0 ? this.steps[this.steps.length - 1] : null;
  }

  /**
   * The questions of MCP servers waiting for the user's answer (elicitation), shown under the
   * panel so they don't hide in a collapsed step. Only while the answer runs: the stream is the
   * only way the answer gets back to the waiting tool call.
   */
  get openQuestions(): IAgentStep[] {
    if (!this.isProcessing) return [];
    return this.steps.filter(step => elicitationOf(step)?.status === 'pending');
  }

  /** How a question ended (or that it waits), with the values the user sent. */
  questionOutcome(step: IAgentStep): string | null {
    const question = elicitationOf(step);
    if (!question) return null;
    const status = question.status === 'accept' && question.mode === 'url' ? 'opened'
      : question.auto ? 'auto'
      : question.remember ? `remember.${question.remember}` : question.status;
    const outcome = this.translate.instant(`message.question.status.${status}`);
    const values = Object.entries(question.answer ?? {}).map(([name, value]) => {
      const label = question.schema?.properties?.[name]?.title || name;
      const text = typeof value === 'boolean'
        ? this.translate.instant(value ? 'message.question.yes' : 'message.question.no')
        : Array.isArray(value) ? value.join(', ') : String(value);
      return `${label}: ${text}`;
    });
    return values.length ? `${outcome} (${values.join('; ')})` : outcome;
  }

  /**
   * Check if the agent is still processing
   */
  get isProcessing(): boolean {
    return this.status === 'thinking' || this.status === 'responding';
  }

  /**
   * A step is in progress: the model thinks, or a tool runs. Not while the answer's text is
   * written: the steps so far are done then, and the text shows that it grows. The panel is the
   * only sign of a step in progress (the message shows no status label next to it).
   */
  get isWorking(): boolean {
    return this.status === 'thinking';
  }

  /**
   * The end of the reasoning text while it streams in (step_delta events), shown in the
   * collapsed panel under its header, so the thinking is visible without opening it. Once the
   * answer is being written, or a tool runs, it goes. Blank lines are dropped: the panel shows
   * only the last few lines.
   */
  get liveThought(): string | null {
    const step = this.currentStep;
    if (this.status !== 'thinking' || this.isExpanded || !step || step.type !== 'thought' || !step.content) {
      return null;
    }
    const text = step.content.trim().replace(/\s*\n\s*/g, '\n');
    if (text.length <= 280) return text;
    const tail = text.slice(-280);
    const wordStart = tail.indexOf(' ');
    return '…' + (wordStart >= 0 && wordStart < 40 ? tail.slice(wordStart + 1) : tail);
  }

  /**
   * Get dynamic header text based on status and current step
   */
  get headerText(): string {
    if (this.isWorking && this.currentStep) {
      // Show the step in progress
      return this.stepTitle(this.currentStep);
    } else if (this.status === 'error') {
      return this.translate.instant('message.steps.error');
    } else {
      // Show summary when complete
      return this.translate.instant('message.steps.title');
    }
  }

  /**
   * Spelled-out step count for the tooltip and screen readers (the badge shows only the number)
   */
  get stepCountLabel(): string {
    return this.steps.length === 1
      ? this.translate.instant('message.steps.countOne')
      : this.translate.instant('message.steps.count', { count: this.steps.length });
  }

  /**
   * How long a step took, readable at a glance: "530 ms", "2.2 s", "14 s", "1 min 5 s"
   */
  formatDuration(ms: number): string {
    if (ms < 1000) {
      return `${Math.round(ms)} ms`;
    }
    const seconds = ms / 1000;
    if (seconds < 10) {
      const locale = this.translate.currentLang || 'en';
      const text = new Intl.NumberFormat(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(seconds);
      return `${text} s`;
    }
    if (seconds < 60) {
      return `${Math.round(seconds)} s`;
    }
    const minutes = Math.floor(seconds / 60);
    const rest = Math.round(seconds % 60);
    return rest ? `${minutes} min ${rest} s` : `${minutes} min`;
  }

  /**
   * Get icon for an agent step: by its type, or the summary of the oldest messages
   */
  getStepIcon(step: IAgentStep): string {
    if (step.id.startsWith(SUMMARY_STEP_PREFIX)) {
      return 'summarize';
    }
    if (elicitationOf(step)) {
      return 'help';
    }
    const progress = this.progressOf(step);
    if (progress) {
      return progress.done < progress.of ? 'hourglass_top' : 'check_circle';
    }
    const type: AgentStepType = step.type;
    const icons: Record<AgentStepType, string> = {
      thought: 'psychology',
      tool_call: 'build',
      tool_result: 'check_circle',
      observation: 'visibility',
    };
    return icons[type] || 'circle';
  }

  /**
   * The note a knowledge base tool's result is about (kb_read, kb_write, kb_update, kb_archive,
   * and "memory" for the memory tools), to open it on the Knowledge base page
   */
  noteSlug(step: IAgentStep): string | null {
    const slug = step.type === 'tool_result' ? step.metadata?.['kbNote'] : null;
    return typeof slug === 'string' && slug ? slug : null;
  }

  /** The knowledge base of that note: an agent's own one ({vault: id}), else the shared one (no parameter) */
  noteVault(step: IAgentStep): Record<string, number> | null {
    const vault = step.metadata?.['kbVault'];
    return typeof vault === 'number' && vault > 0 ? { vault } : null;
  }

  /**
   * The files of a tool's result (docs/files.md): the ones it created, the ones show_file
   * showed (a tool of older answers), or the files of the notes a knowledge base tool named;
   * shown in the step in place of the metadata. The arrays are the metadata's own, so the
   * template gets the same ones at every check.
   */
  filesOf(step: IAgentStep): IFileRef[] | null {
    for (const key of ['files', 'shownFiles', 'kbFiles'] as const) {
      const files = stepFiles(step, key);
      if (files.length) return files;
    }
    return null;
  }

  /** The step's title; the ones about MCP servers and of a story's builder in the user's language. */
  stepTitle(step: IAgentStep): string {
    if (elicitationOf(step) && step.title.startsWith(QUESTION_TITLE)) {
      return this.translate.instant('message.steps.question') + step.title.slice(QUESTION_TITLE.length);
    }
    const progress = this.progressOf(step);
    if (progress && STORY_PROGRESS[progress.what]) {
      return this.translate.instant(`story.builder.progress.${STORY_PROGRESS[progress.what]}`, progress);
    }
    if (step.metadata?.['mcpServer'] == null) {
      const result = step.title.startsWith(RESULT_PREFIX);
      const story = STORY_STEP_TITLES[result ? step.title.slice(RESULT_PREFIX.length) : step.title];
      if (!story) return step.title;
      const title = this.translate.instant(`story.builder.steps.${story}`);
      return result ? this.translate.instant('story.builder.steps.result', { title }) : title;
    }
    for (const [english, key] of MCP_STEP_TITLES) {
      if (step.title.startsWith(english)) return this.translate.instant(key) + step.title.slice(english.length);
    }
    return step.title;
  }

  /**
   * A step about an MCP server the answer couldn't use (its metadata is shown as the link) or a
   * server's question (shown as its outcome): no metadata as JSON.
   */
  isMcpStep(step: IAgentStep): boolean {
    return step.metadata?.['mcpServer'] != null || elicitationOf(step) != null;
  }

  /**
   * A step about an MCP server the answer couldn't use (metadata {mcpServer, authRequired}):
   * the MCP servers page, to sign in to it or check it. Not for guests, who have no such page.
   */
  mcpLink(step: IAgentStep): McpStepLink | null {
    if (step.type !== 'observation' || step.metadata?.['mcpServer'] == null || this.auth.isGuest) return null;
    return step.metadata['authRequired'] === true ? MCP_SIGN_IN_LINK : MCP_OPEN_LINK;
  }

  /** How far the work is that a tool waits for: its step replaces itself, and its title says all. */
  progressOf(step: IAgentStep): StepProgress | null {
    return (step.metadata?.['progress'] as StepProgress | undefined) ?? null;
  }

  /**
   * TrackBy function for agent steps
   */
  trackStep(index: number, step: IAgentStep): string {
    return step.id;
  }

  /**
   * Handle expansion state change
   */
  onExpandedChange(expanded: boolean): void {
    this.isExpanded = expanded;
    this.expandedChange.emit(expanded);
  }
}
