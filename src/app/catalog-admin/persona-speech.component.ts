import { NgTemplateOutlet } from '@angular/common';
import { Component, EventEmitter, Input, OnDestroy, OnInit, Output } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatRadioModule } from '@angular/material/radio';
import { MatSelectModule } from '@angular/material/select';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import {
  IPersonaSpeech, ISpeechProvider, ISpeechVoice, ISpeechVoices, SpeechMode, SpeechProviderId, VoiceKind
} from '../data/models/speech.model';
import { ApiService } from '../services/api.service';
import { SILENCE } from '../utils/silence';
import { describeHttpError } from './catalog-admin.utils';

const PROVIDER_NAMES: Record<SpeechProviderId, string> = { elevenlabs: 'ElevenLabs', openai: 'OpenAI', local: 'Local' };

/**
 * How an agent's messages are read aloud (docs/read_aloud.md): one voice, or in roleplay a voice
 * per character. The voices come from the server's providers; one the agent has that is not in
 * the list (another provider's, or one that is gone) stays until another is picked.
 */
@Component({
  selector: 'app-persona-speech',
  standalone: true,
  imports: [
    MatButtonModule, MatFormFieldModule, MatIconModule, MatInputModule, MatProgressSpinnerModule, MatRadioModule,
    MatSelectModule, NgTemplateOutlet, TranslateModule
  ],
  templateUrl: './persona-speech.component.html',
  styleUrls: ['./catalog-dialog.scss', './persona-speech.component.scss']
})
export class PersonaSpeechComponent implements OnInit, OnDestroy {
  /** The agent's settings (null: one voice, the server's). */
  @Input() set speech(speech: IPersonaSpeech | null | undefined) {
    this.mode = speech?.mode ?? 'single';
    this.provider = speech?.provider ?? null;
    this.voice = speech?.voice ?? null;
    this.cast = (speech?.cast ?? []).map(({ name, voice, manner }) => ({ name, voice: voice ?? null, manner: manner ?? '' }));
    this.others = {
      female: [...speech?.otherVoices?.female ?? []],
      male: [...speech?.otherVoices?.male ?? []]
    };
    this.user = { name: speech?.user?.name ?? '', voice: speech?.user?.voice ?? null, manner: speech?.user?.manner ?? '' };
  }
  @Output() speechChange = new EventEmitter<IPersonaSpeech | null>();

  readonly kinds: VoiceKind[] = ['female', 'male'];
  mode: SpeechMode = 'single';
  provider: SpeechProviderId | null = null;
  voice: string | null = null;
  cast: { name: string; voice: string | null; manner: string }[] = [];
  others: Record<VoiceKind, string[]> = { female: [], male: [] };
  // Who reads the user's own messages, when a whole chat is read
  user: { name: string; voice: string | null; manner: string } = { name: '', voice: null, manner: '' };

  voices: ISpeechVoices | null = null;
  loadError: string | null = null;
  // The voice whose sample loads or plays
  sampling: string | null = null;
  sampleLoading = false;
  sampleError: string | null = null;
  private audio: HTMLAudioElement | null = null;
  private samples = new Map<string, string>();  // Object URLs, by provider and voice

  constructor(private api: ApiService, private translate: TranslateService) {}

  async ngOnInit(): Promise<void> {
    try {
      this.voices = await this.api.getSpeechVoices();
    } catch (error) {
      this.loadError = describeHttpError(error, this.translate);
    }
  }

  ngOnDestroy(): void {
    this.audio?.pause();
    this.audio = null;
    this.samples.forEach(url => URL.revokeObjectURL(url));
  }

  /** The providers to pick from: the server's, and the agent's if it isn't set up (any more). */
  get providers(): { id: SpeechProviderId; name: string; missing: boolean }[] {
    const known = (this.voices?.providers ?? []).map(({ id, name }) => ({ id, name, missing: false }));
    if (this.provider && !known.some(p => p.id === this.provider)) {
      known.push({ id: this.provider, name: PROVIDER_NAMES[this.provider], missing: this.voices !== null });
    }
    return known;
  }

  get current(): ISpeechProvider | null {
    return this.voices?.providers.find(p => p.id === this.provider) ?? null;
  }

  /** "ElevenLabs, George": what reads when the agent leaves it to the server. */
  get serverDefault(): string {
    const provider = this.voices?.providers.find(p => p.id === this.voices?.defaultProvider);
    if (!provider) return '';
    const voice = provider.voices.find(v => v.id === this.voices?.defaultVoice);
    return voice ? `${provider.name}, ${voice.name}` : provider.name;
  }

  /** The voices of the picked provider, with picked ones it doesn't list. */
  options(picked: (string | null)[], kind?: VoiceKind): ISpeechVoice[] {
    const all = this.current?.voices ?? [];
    const listed = kind ? all.filter(v => !v.kind || v.kind === kind || picked.includes(v.id)) : all;
    const missing = picked.filter((id): id is string => !!id && !all.some(v => v.id === id));
    return [...listed, ...missing.map(id => ({ id, name: id, description: '' }))];
  }

  /** A voice by its name; null: the provider's own default. */
  voiceName(voice: string | null): string {
    const id = voice ?? this.current?.defaultVoice;
    const name = this.current?.voices.find(v => v.id === id)?.name ?? id ?? '';
    return voice ? name : `${this.translate.instant('speech.agent.default')}${name ? ` (${name})` : ''}`;
  }

  voiceNames(voices: string[]): string {
    return voices.map(voice => this.voiceName(voice)).join(', ');
  }

  setMode(mode: SpeechMode): void {
    this.mode = mode;
    if (mode === 'roleplay' && this.cast.length === 0) this.addCharacter();
    this.emit();
  }

  /** Voices belong to a provider: another one starts without them, the characters stay. */
  setProvider(provider: SpeechProviderId | null): void {
    this.provider = provider;
    this.voice = null;
    this.cast.forEach(member => member.voice = null);
    this.others = { female: [], male: [] };
    this.user.voice = null;
    this.emit();
  }

  setVoice(voice: string | null): void {
    this.voice = voice;
    this.emit();
  }

  addCharacter(): void {
    this.cast.push({ name: '', voice: null, manner: '' });
  }

  removeCharacter(index: number): void {
    this.cast.splice(index, 1);
    this.emit();
  }

  setCharacter(index: number, change: { name?: string; voice?: string | null; manner?: string }): void {
    Object.assign(this.cast[index], change);
    this.emit();
  }

  setUser(change: { name?: string; voice?: string | null; manner?: string }): void {
    Object.assign(this.user, change);
    this.emit();
  }

  setOthers(kind: VoiceKind, voices: string[]): void {
    this.others[kind] = voices;
    this.emit();
  }

  private emit(): void {
    const cast = this.cast.map(({ name, voice, manner }) => ({ name: name.trim(), voice, manner: manner.trim() || null }))
      .filter(member => member.name);
    const { name, voice, manner } = this.user;
    const user = name.trim() || voice || manner.trim() ? { name: name.trim() || null, voice, manner: manner.trim() || null } : null;
    const isDefault = this.mode === 'single' && !this.provider && cast.length === 0 && !user;
    this.speechChange.emit(isDefault ? null : {
      mode: this.mode, provider: this.provider, voice: this.voice, cast, otherVoices: this.others, user
    });
  }

  /** Play a voice's sample, or stop the one that plays. */
  async playSample(voice: string | null): Promise<void> {
    const provider = this.provider;
    const wanted = voice ?? this.current?.defaultVoice;
    this.audio?.pause();
    this.sampleError = null;
    this.sampleLoading = false;
    if (!provider || !wanted || this.sampling === wanted) {
      this.sampling = null;
      return;
    }
    this.sampling = wanted;
    this.sampleLoading = true;
    if (!this.audio) {
      this.audio = new Audio(SILENCE);
      this.audio.play().catch(() => undefined);
    }
    const audio = this.audio;
    audio.onended = null;
    const key = `${provider}/${wanted}`;
    try {
      let url = this.samples.get(key);
      if (!url) {
        url = URL.createObjectURL(await this.api.getVoiceSample(provider, wanted));
        this.samples.set(key, url);
      }
      if (this.sampling !== wanted) return;
      audio.src = url;
      audio.onended = () => this.sampling = null;
      await audio.play();
    } catch (error) {
      if (this.sampling !== wanted) return;
      this.sampling = null;
      // A browser that wants a new tap for the sound: the next one has the sample already
      if (!(error instanceof DOMException)) this.sampleError = describeHttpError(error, this.translate);
    } finally {
      if (this.sampling === wanted || this.sampling === null) this.sampleLoading = false;
    }
  }

  /** What the button of a voice's sample does now. */
  sampleLabel(voice: string | null): string {
    if (!this.isSampling(voice)) return 'speech.agent.sample';
    return this.sampleLoading ? 'speech.agent.sampleLoading' : 'speech.agent.stopSample';
  }

  isSampling(voice: string | null): boolean {
    return this.sampling !== null && this.sampling === (voice ?? this.current?.defaultVoice);
  }
}
