import { HttpErrorResponse } from '@angular/common/http';
import { of } from 'rxjs';
import { IStory, IStoryCast, IStoryCastMember, IStoryChange } from '../data/models/story.model';
import { StoryCastComponent } from './story-cast.component';
import { StoryChangeComponent } from './story-change.component';
import { voiceName } from './story-text';
import { StoryVoiceDialogComponent } from './story-voice-dialog.component';

const translate = { currentLang: 'en', instant: (key: string, params: object = {}) => [key, ...Object.values(params)].join(' ') } as any;
const member = (name: string, voice: string, more: Partial<IStoryCastMember> = {}): IStoryCastMember => ({
  name, role: 'character', voice, chosen: false, scenes: [1], lines: 2, trial: { scene: 11, line: 3, text: '[dry] Ninety steps to the top.' }, ...more
});
const cast = (more: Partial<IStoryCast> = {}): IStoryCast => ({
  version: 'c1', provider: 'ElevenLabs', own: false, characters: [
    member('Narrator', 'v1', { role: 'narrator' }), member('Ann', 'v2', { manner: 'dry' }), member('Ben', 'v3', { role: 'player' })
  ],
  voices: [
    { id: 'v1', name: 'George', description: 'male, old, british', kind: 'male' }, { id: 'v2', name: 'Nora', description: 'female, young, american', kind: 'female' },
    { id: 'v3', name: 'Otto', description: 'male, young, british', kind: 'male' }, { id: 'v4', name: 'Iris', description: 'female, young, british', kind: 'female' }
  ], ...more
});
const story = (castVersion = 'c1') => ({
  conversationId: 'c1', castVersion, creditsPerCharacter: 0.4, scenes: [{ id: 11, number: 1, title: 'Stairs', lines: [{ speaker: 'Ben', text: '' }, { speaker: 'Ann', text: '' }] }]
}) as unknown as IStory;

describe('voiceName', () => {
  it('parts the name of a voice from what it says about it', () => {
    const named = (name: string) => voiceName({ id: 'v', name, description: 'female, young' });
    expect(named('Jessica - Playful, Bright, Warm')).toEqual({ name: 'Jessica', about: 'Playful, Bright, Warm' });
    expect(named('Ann-Marie')).toEqual({ name: 'Ann-Marie', about: 'female, young' });
  });
});

/** Who speaks, on the page. */
describe('StoryCastComponent', () => {
  let card: StoryCastComponent;
  let api: jasmine.SpyObj<any>;
  let dialog: jasmine.SpyObj<any>;

  beforeEach(() => {
    api = jasmine.createSpyObj('ApiService', ['getStoryCast', 'getStoryVoicePrice']);
    api.getStoryCast.and.callFake(async () => cast());
    api.getStoryVoicePrice.and.resolveTo({ characters: 5000, scenes: 3, seconds: 300, credits: 2010 });
    dialog = jasmine.createSpyObj('MatDialog', ['open']);
    card = new StoryCastComponent(api, translate, dialog, { pause: () => undefined } as any);
    card.story = story();
  });

  it('asks for the cast again only once it is another one', async () => {
    card.ngOnChanges();
    card.ngOnChanges();
    await Promise.resolve();
    expect(api.getStoryCast).toHaveBeenCalledTimes(1);
    card.story = story('c2');
    card.ngOnChanges();
    expect(api.getStoryCast).toHaveBeenCalledTimes(2);
    expect(card.colorOf(cast().characters[1])).toBe(2);  // As in the scripts
    expect(card.colorOf(cast().characters[0])).toBe(0);
  });

  it('says what the way back to the voices of the agent takes', async () => {
    await card.load();
    expect(api.getStoryVoicePrice).not.toHaveBeenCalled();
    api.getStoryCast.and.resolveTo(cast({ own: true }));
    await card.load();
    expect(card.agentsCredits).toBe('2,000');
  });

  it('gives on what was picked, and nothing if the dialog is closed', async () => {
    const changed = jasmine.createSpy('changed');
    card.changed.subscribe(changed);
    await card.load();
    dialog.open.and.returnValue({ afterClosed: () => of(undefined) });
    await card.pick(card.cast!.characters[1]);
    expect(changed).not.toHaveBeenCalled();
    dialog.open.and.returnValue({ afterClosed: () => of({ name: 'Ann', voice: 'v4' }) });
    await card.pick(card.cast!.characters[1]);
    expect(changed).toHaveBeenCalledOnceWith({ name: 'Ann', voice: 'v4' });
  });
});

/** Another voice for one of them. */
describe('StoryVoiceDialogComponent', () => {
  let ask: StoryVoiceDialogComponent;
  let api: jasmine.SpyObj<any>;
  let ref: jasmine.SpyObj<any>;
  const open = (who: number) => {
    const known = cast();
    ask = new StoryVoiceDialogComponent({ story: story(), cast: known, member: known.characters[who] }, ref, api, translate, {} as any);
    return known.voices;
  };

  beforeEach(() => {
    api = jasmine.createSpyObj('ApiService', ['getStoryVoicePrice', 'getStoryVoiceSample', 'tryStoryVoice']);
    ref = jasmine.createSpyObj('MatDialogRef', ['close']);
  });
  afterEach(() => ask.ngOnDestroy());

  it('finds voices by the beginnings of words', () => {
    const voices = open(1);
    const names = () => ask.voices.map(voice => voice.name);
    expect(names()).toEqual(['George', 'Nora', 'Otto', 'Iris']);
    ask.words = 'You brit';
    expect(names()).toEqual(['Otto', 'Iris']);
    ask.kind = 'female';
    expect(names()).toEqual(['Iris']);
    ask.words = 'male';  // Not the end of "female"
    expect(names()).toEqual([]);
    expect(ask.speaks(voices[2])).toBe('Ben');
    expect(ask.speaks(voices[1])).toBe('');  // Their own
  });

  it('says what a voice takes before it can be taken', async () => {
    const voices = open(1);
    let answer: (price: object) => void = () => undefined;
    api.getStoryVoicePrice.and.returnValue(new Promise(done => answer = done));
    const first = ask.pick(voices[3]);
    expect(ask.takes).toBe('story.cast.counting');
    answer({ characters: 300, scenes: 2, seconds: 20, credits: 120 });
    await first;
    expect(ask.takes).toBe('story.cast.price Ann 2 120');
    ask.save();
    expect(ref.close).toHaveBeenCalledOnceWith({ name: 'Ann', voice: 'v4' });
    // The price of a voice that isn't the picked one any more doesn't count
    const late = ask.pick(voices[2]);
    void ask.pick(voices[1]);
    answer({ characters: 1, scenes: 1, seconds: 1, credits: 1 });
    await late;
    expect(ask.price).toBeNull();
    expect(ask.changed).toBeFalse();
  });

  it('changes how somebody speaks without another voice', () => {
    open(1);
    expect(ask.changed).toBeFalse();
    ask.manner = ' ';
    expect(ask.changed).toBeTrue();
    ask.save();
    expect(ref.close).toHaveBeenCalledOnceWith({ name: 'Ann', manner: '' });
  });

  it('says that the voice service refused a line', async () => {
    open(1);
    expect(ask.trialPrice).toBe('12');
    const detail = new Blob([JSON.stringify({ detail: 'refused' })]);
    api.tryStoryVoice.and.rejectWith(new HttpErrorResponse({ status: 502, error: detail }));
    await ask.playTrial();
    expect(api.tryStoryVoice).toHaveBeenCalledOnceWith('c1', { scene: 11, line: 3, voice: 'v2' });
    expect(ask.error).toBe('story.cast.refused');
  });
});

/** What an answer changed, in words. */
describe('StoryChangeComponent', () => {
  it('names scenes, voices, notes and title', () => {
    const shown = new StoryChangeComponent(translate);
    shown.story = story();
    const scene = (id: number, how: 'changed' | 'new') => ({ id, number: id - 10, title: 'Stairs', how });
    shown.change = {
      id: 1, takenBack: false, title: true, notes: true, voices: ['Narrator', 'Ann'], scenes: [scene(11, 'changed'), scene(12, 'new')],
      since: { scenes: [], texts: [], all: false, whole: false }
    } as IStoryChange;
    shown.ngOnChanges();
    expect(shown.items.map(one => one.text + one.how)).toEqual([
      '1. Stairs', '2. Stairs (story.builder.new)', 'story.builder.voicesOf speech.narrator, Ann', 'story.notes', 'story.builder.titleOf'
    ]);
    expect(shown.items.map(one => one.shows)).toEqual([11, null, 'voices', 'notes', null]);
  });
});
