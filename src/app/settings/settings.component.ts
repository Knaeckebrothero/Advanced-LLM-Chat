import { Component } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatIconModule } from '@angular/material/icon';
import { MatDialogRef } from '@angular/material/dialog';
import { SettingsStateService } from '../services/settings-state.service';
import { CatalogService } from '../services/catalog.service';
import { AppSettings, BACKGROUND_BLUR_MAX, BACKGROUND_DIM_MAX, BackgroundChoice, EditingMode } from '../models/settings.model';
import {
  BackgroundService,
  BUILT_IN_BACKGROUNDS,
  DEFAULT_BACKGROUND_BLUR,
  DEFAULT_BACKGROUND_DIM,
} from '../services/background.service';
import { Language, Theme } from '../models/enum';
import { IPublicModel, IPublicPersona } from '../data/models/catalog.model';
import { ModelSelectComponent } from '../components/catalog/model-select.component';
import { PersonaSelectComponent } from '../components/catalog/persona-select.component';
import { Observable } from 'rxjs';
import {TranslateModule, TranslatePipe, TranslateService} from '@ngx-translate/core';
import { ChatStateService } from '../services/chat-state.service';
import { AuthService } from '../auth/auth.service';
import { Conversation } from '../data/objects/conversation';
import { IConversationFile } from '../data/models/api.model';
import { describeHttpError } from '../catalog-admin/catalog-admin.utils';
import { ISpeechPrompts, SpeechMode } from '../data/models/speech.model';
import { ApiService } from '../services/api.service';
import { FamilyModeService } from '../services/family-mode.service';
import { ConversationFilesDialogService } from '../components/conversation-files/conversation-files-dialog.service';


@Component({
  selector: 'app-settings',
  standalone: true,
  imports: [CommonModule, MatIconModule, TranslateModule, ModelSelectComponent, PersonaSelectComponent],
  templateUrl: './settings.component.html',
  styleUrls: ['./settings.component.scss'],
})
export class SettingsComponent {
  settings$: Observable<AppSettings | null>;
  models$: Observable<IPublicModel[]>;
  // The agents to offer (without the hidden ones while this device is in family mode)
  personas$: Observable<IPublicPersona[]>;

  themeOptions = [
    { value: Theme.Light, icon: 'light_mode', label: 'Light' },
    { value: Theme.Dark, icon: 'dark_mode', label: 'Dark' },
    { value: Theme.Auto, icon: 'brightness_auto', label: 'Auto' },
  ];

  // Each language by its own name, so it can be found in a language one doesn't read
  languageOptions = [
    { value: Language.English, label: 'English' },
    { value: Language.German, label: 'Deutsch' },
  ];

  backgroundOptions: { value: BackgroundChoice; label: string }[] = [
    { value: 'none', label: 'background.none' },
    { value: 'aurora', label: 'background.aurora' },
    { value: 'ridges', label: 'background.ridges' },
    { value: 'custom', label: 'background.custom' },
  ];
  editingOptions: { value: EditingMode; icon: string; label: string }[] = [
    { value: 'guided', icon: 'auto_awesome', label: 'editing.guided' },
    { value: 'manual', icon: 'edit_note', label: 'editing.manual' },
  ];
  readonly dimMax = BACKGROUND_DIM_MAX;
  readonly blurMax = BACKGROUND_BLUR_MAX;
  customImageUrl$: Observable<string | null>;
  // Slider values while dragging (saved on release)
  dimPreview: number | null = null;
  blurPreview: number | null = null;
  imageError: string | null = null;
  // Conversation import; guests can't, their conversations are not kept
  readonly canImport: boolean;
  // Only signed-in users have a memory (the knowledge base)
  readonly hasMemory: boolean;
  // Read aloud (docs/read_aloud.md): the default prompts, and the one that is shown
  speechPrompts: ISpeechPrompts | null = null;
  speechMode: SpeechMode = 'single';
  readonly speechModes: { value: SpeechMode; icon: string; label: string }[] = [
    { value: 'single', icon: 'record_voice_over', label: 'speech.modes.single' },
    { value: 'roleplay', icon: 'theater_comedy', label: 'speech.modes.roleplay' },
  ];
  readonly speechModelOptions: { value: boolean; icon: string; label: string }[] = [
    { value: false, icon: 'push_pin', label: 'speech.settings.fixedModel' },
    { value: true, icon: 'forum', label: 'speech.settings.chatModel' },
  ];
  importing = false;
  importedCount = 0;
  importErrors: string[] = [];

  constructor(
    private settingsState: SettingsStateService,
    private dialogRef: MatDialogRef<SettingsComponent>,
    private translate: TranslateService,
    private catalogService: CatalogService,
    private backgroundService: BackgroundService,
    private chatState: ChatStateService,
    authService: AuthService,
    readonly familyMode: FamilyModeService,
    private filesDialog: ConversationFilesDialogService,
    api: ApiService
  ) {
    this.canImport = !authService.isGuest;
    this.hasMemory = !authService.isGuest;
    if (!authService.isGuest) {
      // Not reachable: the section stays away
      api.getSpeechPrompts().then(prompts => this.speechPrompts = prompts, () => undefined);
    }
    this.customImageUrl$ = this.backgroundService.customImageUrl$;
    this.settings$ = this.settingsState.settings$;
    this.models$ = this.catalogService.models$;
    this.personas$ = this.catalogService.visiblePersonas$;
  }

  updateTheme(theme: Theme): void {
    this.settingsState.updateSettings({ theme });
  }

  updateLanguage(language: Language): void {
    this.settingsState.updateSettings({ language });
  }

  /** Model for new conversations; null = the first model of the catalog. */
  updateDefaultModel(defaultModelId: number | null): void {
    this.settingsState.updateSettings({ defaultModelId });
  }

  editingMode(settings: AppSettings): EditingMode {
    return settings.editingMode ?? 'guided';
  }

  /** What agents hide on their own, in the user's words; empty: nothing. */
  updateAutoHide(autoHidePrompt: string): void {
    this.settingsState.updateSettings({ autoHidePrompt: autoHidePrompt.trim() });
  }

  updateEditingMode(editingMode: EditingMode) {
    this.settingsState.updateSettings({ editingMode });
  }

  /** The model of the memory review; null = the conversation's model. */
  updateMemoryModel(memoryModelId: number | null): void {
    this.settingsState.updateSettings({ memoryModelId });
  }

  /** The model that rewrites a message before it is read aloud; null = the auxiliary model. */
  updateSpeechModel(speechModelId: number | null): void {
    this.settingsState.updateSettings({ speechModelId });
  }

  /** Whether the chat's own model rewrites, which knows the whole chat; the other one steps in when it can't. */
  updateSpeechChatModel(speechChatModel: boolean): void {
    this.settingsState.updateSettings({ speechChatModel });
  }

  /** A speech model that is gone from the catalog counts as the auxiliary model. */
  selectedSpeechModel(settings: AppSettings, models: IPublicModel[]): number | null {
    const id = settings.speechModelId ?? null;
    return models.some(m => m.id === id) ? id : null;
  }

  /** The user's own rules for the mode that is shown; null: the default ones. */
  ownSpeechPrompt(settings: AppSettings): string | null {
    return (this.speechMode === 'single' ? settings.speechPromptSingle : settings.speechPromptRoleplay) ?? null;
  }

  /** Save the rules; an empty text, and the default one, follow the server's default. */
  updateSpeechPrompt(text: string | null): void {
    const rules = text?.trim() || null;
    const own = rules === this.speechPrompts?.[this.speechMode].rules.trim() ? null : rules;
    this.settingsState.updateSettings(
      this.speechMode === 'single' ? { speechPromptSingle: own } : { speechPromptRoleplay: own });
  }

  /** The models that can review conversations for the memory: it needs tools. */
  toolModels(models: IPublicModel[]): IPublicModel[] {
    return models.filter(m => m.supportsTools);
  }

  /** A memory model that is gone from the catalog (or lost its tools) counts as the conversation's model. */
  selectedMemoryModel(settings: AppSettings, models: IPublicModel[]): number | null {
    const id = settings.memoryModelId ?? null;
    return models.some(m => m.id === id && m.supportsTools) ? id : null;
  }

  /** The agent new conversations start with; null = none. */
  updateDefaultPersona(defaultPersonaId: number | null): void {
    this.settingsState.updateSettings({ defaultPersonaId });
  }

  /** A default agent that is gone from the catalog (or hidden on this device) counts as none. */
  selectedDefaultPersona(settings: AppSettings, personas: IPublicPersona[]): number | null {
    return CatalogService.defaultPersona(settings.defaultPersonaId, personas)?.id ?? null;
  }

  /** A default model that is gone from the catalog counts as automatic. */
  selectedDefaultModel(settings: AppSettings, models: IPublicModel[]): number | null {
    const id = settings.defaultModelId ?? null;
    return models.some(m => m.id === id) ? id : null;
  }

  activeBackground(settings: AppSettings): BackgroundChoice {
    return settings.background ?? 'none';
  }

  /** CSS background of a choice's thumbnail. */
  backgroundThumb(choice: BackgroundChoice, customUrl: string | null): string | null {
    if (choice === 'custom') {
      return customUrl ? `url("${customUrl}")` : null;
    }
    if (choice === 'none') {
      return null;
    }
    return `url("${this.backgroundService.builtInUrl(choice as keyof typeof BUILT_IN_BACKGROUNDS)}")`;
  }

  /** Pick a background; "Your image" without an image in this browser opens the file picker. */
  chooseBackground(choice: BackgroundChoice, customUrl: string | null, fileInput: HTMLInputElement): void {
    this.imageError = null;
    if (choice === 'custom' && !customUrl) {
      fileInput.click();
      return;
    }
    this.settingsState.updateSettings({ background: choice });
  }

  async onImageSelected(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';  // Picking the same file again still fires change
    if (!file) {
      return;
    }
    this.imageError = null;
    try {
      await this.backgroundService.setCustomImage(file);
    } catch (error) {
      const reason = error instanceof Error ? error.message : '';
      this.imageError = reason === 'too-large' ? 'background.errorTooLarge' : 'background.errorNotImage';
    }
  }

  removeCustomImage(): void {
    this.imageError = null;
    this.backgroundService.removeCustomImage();
  }

  backgroundDim(settings: AppSettings): number {
    return this.dimPreview ?? settings.backgroundDim ?? DEFAULT_BACKGROUND_DIM;
  }

  backgroundBlur(settings: AppSettings): number {
    return this.blurPreview ?? settings.backgroundBlur ?? DEFAULT_BACKGROUND_BLUR;
  }

  previewDim(event: Event): void {
    this.dimPreview = Number((event.target as HTMLInputElement).value);
    this.backgroundService.preview({ dim: this.dimPreview, blur: this.blurPreview ?? undefined });
  }

  previewBlur(event: Event): void {
    this.blurPreview = Number((event.target as HTMLInputElement).value);
    this.backgroundService.preview({ dim: this.dimPreview ?? undefined, blur: this.blurPreview });
  }

  async saveBackgroundAdjustments(): Promise<void> {
    const changes: Partial<AppSettings> = {};
    if (this.dimPreview !== null) {
      changes.backgroundDim = this.dimPreview;
    }
    if (this.blurPreview !== null) {
      changes.backgroundBlur = this.blurPreview;
    }
    await this.settingsState.updateSettings(changes);
    this.dimPreview = null;
    this.blurPreview = null;
    this.backgroundService.clearPreview();
  }

  /** Imports the chosen conversation files. If all of them worked, the dialog closes and the last one opens. */
  async onImportSelected(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const files = Array.from(input.files ?? []);
    input.value = '';  // Picking the same file again still fires change
    if (files.length === 0) {
      return;
    }
    this.importing = true;
    this.importedCount = 0;
    this.importErrors = [];
    let imported: Conversation | null = null;
    for (const file of files) {
      let parsed: IConversationFile;
      try {
        parsed = JSON.parse(await file.text());
      } catch {
        this.importErrors.push(this.translate.instant('conversations.invalidJson', { file: file.name }));
        continue;
      }
      if (parsed?.type !== 'advanced-llm-chat-conversation') {
        this.importErrors.push(this.translate.instant('conversations.invalidFile', { file: file.name }));
        continue;
      }
      try {
        imported = await this.chatState.importConversation(parsed);
        this.importedCount++;
      } catch (error) {
        this.importErrors.push(`${file.name}: ${describeHttpError(error, this.translate)}`);
      }
    }
    this.importing = false;
    if (imported && this.importErrors.length === 0) {
      this.dialogRef.close({ openConversationId: imported.id });
    }
  }

  /**
   * The files of all conversations, over the settings. A conversation picked there opens: the
   * settings close for it, like after an import.
   */
  showAllFiles(): void {
    this.filesDialog.openAll().afterClosed().subscribe(result => {
      if (result?.openConversationId) {
        this.dialogRef.close({ openConversationId: result.openConversationId });
      }
    });
  }

  close(): void {
    this.dialogRef.close();
  }
}
