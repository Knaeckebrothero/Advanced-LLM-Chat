import { Component, ElementRef, EventEmitter, Input, OnChanges, Output, SimpleChanges, ViewChild } from '@angular/core';
import { TranslateModule } from '@ngx-translate/core';
import { ISpeechScript } from '../../../data/models/speech.model';
import { IShownLine, isNarrator, lineAt, shownLines } from './speech-script';

/**
 * What is read aloud, with the voices (docs/read_aloud.md): marks the line that is read and keeps
 * it in sight, in its own box. A tap on a line asks to play from there.
 */
@Component({
  selector: 'app-speech-script',
  standalone: true,
  imports: [TranslateModule],
  templateUrl: './speech-script.component.html',
  styleUrls: ['./speech-script.component.scss']
})
export class SpeechScriptComponent implements OnChanges {
  @Input({ required: true }) script!: ISpeechScript;
  @Input() time: number | null = null;  // Where the audio is, in seconds; null: not begun
  @Input() playing = false;
  @Input() jumps = false;  // A tap on a line can play from there
  @Output() jump = new EventEmitter<number>();
  @ViewChild('linesBox') private linesRef?: ElementRef<HTMLElement>;

  readonly isNarrator = isNarrator;
  lines: IShownLine[] = [];
  voices: { speaker: string; color: number; voice: string }[] = [];
  current = -1;  // The line that is read now

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['script']) {
      this.lines = shownLines(this.script);
      this.voices = [];
      for (const { speaker, color } of this.lines) {
        // "George - Warm, Captivating Storyteller": the name is enough here
        const voice = (this.script.voices[speaker] ?? '').split(' - ')[0];
        if (voice && !this.voices.some(shown => shown.speaker === speaker)) this.voices.push({ speaker, color, voice });
      }
      this.current = -1;
      this.linesRef?.nativeElement.scrollTo({ top: 0 });
    }
    const current = this.time === null ? -1 : lineAt(this.lines, this.time);
    if (current === this.current) return;
    this.current = current;
    // Once the lines are there: the script may be new
    if (this.playing || changes['script']) setTimeout(() => this.showCurrent());
  }

  tap(line: IShownLine): void {
    if (this.jumps && this.lines.length > 1 && line.start !== null) this.jump.emit(line.start);
  }

  /** Scrolls only the script's own box, never the chat. */
  private showCurrent(): void {
    const box = this.linesRef?.nativeElement;
    const line = box?.children[this.current] as HTMLElement | undefined;
    if (!box || !line) return;
    box.scrollTo({ top: line.offsetTop - (box.clientHeight - line.offsetHeight) / 2, behavior: 'smooth' });
  }
}
