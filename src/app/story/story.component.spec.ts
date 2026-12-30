import { HttpErrorResponse } from '@angular/common/http';
import { convertToParamMap } from '@angular/router';
import { BehaviorSubject, of, Subject } from 'rxjs';
import { shownLines } from '../chat-ui/chat-ui-message/speech-player/speech-script';
import { IStory, IStoryScene } from '../data/models/story.model';
import { StoryComponent } from './story.component';
import { sceneScript } from './story-text';

/** The page of a story (docs/stories.md): what its bar says and offers, state by state. */
describe('StoryComponent', () => {
  let page: StoryComponent;
  let api: jasmine.SpyObj<any>;
  let listen: any;
  let router: jasmine.SpyObj<any>;
  let snackBar: jasmine.SpyObj<any>;
  let query: BehaviorSubject<any>;
  let dialog: jasmine.SpyObj<any>;

  const scene = (id: number, status: IStoryScene['status'], more: Partial<IStoryScene> = {}): IStoryScene => ({
    id, number: id, title: `Scene ${id}`, place: '', happens: '', goesOn: false, status, script: status === 'waiting' ? null : 'Ann: Hi.',
    scriptVersion: '', lines: [], parts: [], duration: status === 'voiced' ? 10 : null, characters: 7, audio: '', canUndo: false,
    chatChanged: false, gone: false, ...more
  });
  const story = (scenes: IStoryScene[], more: Partial<IStory> = {}): IStory => ({
    conversationId: 'c1', title: 'Play', style: 'free', notes: 'Notes', notesVersion: '', changes: [], marks: [], running: false, scenes, leftOut: '', newMessages: 0,
    messages: 9, unjoined: 0, hasVoices: true, missing: { characters: 0, seconds: 0 }, seconds: 0, castVersion: 'c', version: 'v', ...more
  });
  const refused = { key: 'k', first: 0, last: 0, status: 'refused' as const, characters: 3, again: false, cuttable: true, takes: [] };
  const show = (value: IStory) => { page.story = value; return page; };

  beforeEach(() => {
    api = jasmine.createSpyObj('ApiService', ['getStory', 'getStoryCredits', 'runStory', 'changeStoryScene', 'speakStoryLineAgain', 'changeStoryCast', 'turnStoryBack']);
    api.getStory.and.resolveTo(null);
    listen = {
      conversationId: null, playing: false, waiting: false, offset: 0, current: null, from: null, update: () => undefined,
      start: jasmine.createSpy('start'), pause: jasmine.createSpy('pause')
    };
    router = jasmine.createSpyObj('Router', ['navigate']);
    snackBar = jasmine.createSpyObj('MatSnackBar', ['open']);
    dialog = jasmine.createSpyObj('MatDialog', ['open']);
    query = new BehaviorSubject(convertToParamMap({}));
    const translate = { currentLang: 'en', instant: (key: string, params: object = {}) => [key, ...Object.values(params)].join(' ') };
    page = new StoryComponent(
      { paramMap: of(convertToParamMap({ conversationId: 'c1' })), queryParamMap: query } as any, { getModel: () => undefined } as any, listen, api,
      { conversations$: of([]), visibleConversations$: of([]) } as any, {} as any, router, snackBar, translate as any, { rate: 1 } as any, dialog
    );
  });
  afterEach(() => page.ngOnDestroy());

  it('offers what comes next', () => {
    const missing = { characters: 100, seconds: 7 };
    expect(show(story([], { running: true })).main).toBe('stop');
    expect(show(story([], { error: 'refused' })).main).toBe('go_on');
    expect(show(story([scene(1, 'written'), scene(2, 'waiting')])).main).toBe('go_on');
    expect(show(story([scene(1, 'written')], { missing })).main).toBe('voices');
    expect(show(story([scene(1, 'written')], { missing, hasVoices: false })).main).toBeNull();
    expect(show(story([scene(1, 'voiced')])).main).toBe('listen');
    listen.conversationId = 'c1';
    listen.playing = true;
    expect(page.main).toBe('pause');
  });

  it('goes on with the other voices after the service refused several, and only then', () => {
    const missing = { characters: 100, seconds: 7 };
    const scenes = [scene(1, 'written', { parts: [refused] }), scene(2, 'written')];
    expect(show(story(scenes, { missing, error: 'refused_often' })).main).toBe('voices');
    expect(show(story([scene(1, 'written', { error: 'refused' })], { missing })).main).toBe('go_on');
  });

  it('shows how far the steps are', () => {
    const states = () => page.steps.map(step => `${step.label} ${step.state} ${step.count ?? ''}`.trim());
    show(story([], { running: true, step: 'cut', notes: null }));
    expect(states()).toEqual(['scenes now', 'notes open', 'text open', 'join open', 'voices open']);
    show(story([scene(1, 'written'), scene(2, 'writing')], { running: true, step: 'write' }));
    expect(states()).toEqual(['scenes done', 'notes done', 'text now 1/2', 'join open', 'voices open']);
    show(story([scene(1, 'written'), scene(2, 'written')], { running: true, step: 'join', unjoined: 1 }));
    expect(states()).toEqual(['scenes done', 'notes done', 'text done', 'join now', 'voices open']);
    show(story([scene(1, 'voiced'), scene(2, 'written')], { hasVoices: false }));
    expect(states()).toEqual(['scenes done', 'notes done', 'text done', 'join done']);
    show(story([scene(1, 'written')]));
    expect(states()).toEqual(['scenes done', 'notes done', 'text done', 'voices open']);
  });

  it('says how many scenes are being written at the same time', () => {
    const writing = (...states: IStoryScene['status'][]) =>
      show(story(states.map((status, n) => scene(n + 1, status)), { running: true, step: 'write' })).hint;
    expect(writing('writing', 'writing')).toBe('story.hint.writeAll 0 2');
    expect(writing('writing', 'written', 'waiting')).toBe('story.hint.writeOthers 1 3');
    expect(writing('voiced', 'writing')).toBe('story.hint.write 2 2');
  });

  it('says that a line is spoken again, while its scene can be heard', () => {
    const again = scene(1, 'voiced', { parts: [{ ...refused, status: 'ready', again: true }] });
    expect(show(story([again], { running: true })).hint).toBe('story.hint.again 1');
    expect(show(story([again, scene(2, 'voicing')], { running: true, step: 'voices' })).hint).toBe('story.hint.voices 1 2');
  });

  it('goes on where it was stopped before the scenes were joined', () => {
    const missing = { characters: 100, seconds: 7 };
    show(story([scene(1, 'written'), scene(2, 'written')], { missing, unjoined: 1 }));
    expect(page.main).toBe('go_on');
    expect(page.hint).toBe('story.hint.stopped');
  });

  it('says what is wrong, and what the voices take', () => {
    expect(show(story([scene(1, 'waiting', { error: 'refused' })])).hint).toBe('story.hint.oneFailed Scene 1 1');
    show(story([scene(1, 'written')], { missing: { characters: 4000, seconds: 240, credits: 880 } }));
    page.creditsLeft = 500;
    expect(page.hint).toBe('story.hint.written 4 story.hint.creditsOf 880 500');
    expect(page.tooFew).toBeTrue();
    const last = scene(1, 'voiced', { parts: [refused] });
    expect(show(story([last])).hint).toBe('story.hint.refused “Scene 1”');
    expect(page.problems).toEqual([last]);
  });

  it('has the player as its last step, once there is something to hear', () => {
    query.next(convertToParamMap({ view: 'listen' }));
    expect(show(story([scene(1, 'written'), scene(2, 'voicing', { duration: 5 })])).listening).toBeFalse();
    expect(show(story([scene(1, 'written'), scene(2, 'voiced')])).listening).toBeTrue();
    page.showScenes('notes');
    expect(router.navigate).toHaveBeenCalledOnceWith(['/story', 'c1']);
    expect(page.notesOpen).toBeTrue();
    query.next(convertToParamMap({}));
    expect(page.listening).toBeFalse();

    page.act();  // Listen
    expect(listen.start).toHaveBeenCalledOnceWith(page.story);
    expect(router.navigate).toHaveBeenCalledWith(['/story', 'c1'], { queryParams: { view: 'listen' } });
  });

  it('offers everything that was spoken with a line, if it can\'t be cut out', async () => {
    const one = scene(1, 'voiced', { parts: [{ ...refused, status: 'ready', last: 5 }] });
    const again = { line: 3, base: 'v', whole: false };
    const refuse = async (detail: string) => {
      api.speakStoryLineAgain.and.rejectWith(new HttpErrorResponse({ status: 409, error: { detail } }));
      page.speakAgain(one, again);
      await new Promise(done => setTimeout(done));
    };
    show(story([one]));
    await refuse('whole');
    expect([...page.uncut]).toEqual(['k']);
    expect(snackBar.open).not.toHaveBeenCalled();
    await refuse('refused');
    expect(snackBar.open.calls.mostRecent().args[0]).toBe('story.again.refusedBefore');
    await refuse('changed');
    expect(snackBar.open.calls.mostRecent().args[0]).toBe('story.changedMeanwhile');
  });

  it('knows the line that is heard, and the one that is meant when the user begins to write', () => {
    const line = (start: number) => ({ speaker: 'Ann', text: `At ${start}`, start });
    const one = scene(1, 'voiced', { lines: [line(0), line(4), line(8)] });
    show(story([one]));
    expect(page.heard).toBeNull();
    Object.assign(listen, { conversationId: 'c1', current: one, offset: 4.4 });
    expect(page.heard).toBeNull();  // From an earlier visit
    listen.playing = true;
    page.ngDoCheck();
    expect(page.place).toEqual({ scene: 1, number: 1, title: 'Scene 1', how: 'playing', line: 1, text: 'Ann: At 4' });
    const before = page.place;
    page.ngDoCheck();
    expect(page.place).toBe(before);
    page.writes();
    expect(listen.pause).toHaveBeenCalledTimes(1);
    Object.assign(listen, { playing: false, offset: 4.5 });
    page.ngDoCheck();
    expect([page.place!.line, page.place!.how]).toEqual([0, 'paused']);
    listen.from = { sceneId: 1, offset: 4.5 };  // Gone there by hand
    page.ngDoCheck();
    expect(page.place!.line).toBe(1);
  });

  it('saves the new words of a line, with what their voice costs', async () => {
    const line = { speaker: 'Ann', text: 'Hi there.', start: 0 };
    const one = scene(1, 'voiced', { lines: [line], scriptVersion: 'v1', parts: [{ ...refused, key: 'x', status: 'none', first: 1, last: 1, characters: 50 }] });
    api.changeStoryScene.and.resolveTo(story([one]));
    show(story([one], { creditsPerCharacter: 1 }));
    dialog.open.and.returnValue({ afterClosed: () => of({ text: 'Hello.', speak: true }) });
    await page.editLine(one, 0);
    const { data } = dialog.open.calls.mostRecent().args[1];
    expect([data.scene, data.line, data.canSpeak, data.price('Hello.')]).toEqual([1, 1, true, '56']);
    expect(api.changeStoryScene).toHaveBeenCalledOnceWith('c1', 1, { edit: { line: 0, text: 'Hello.', speak: true }, base: 'v1' });
    dialog.open.and.returnValue({ afterClosed: () => of(undefined) });
    await page.editLine(one, 0);
    expect(api.changeStoryScene).toHaveBeenCalledTimes(1);
  });

  it('saves the scenes that are ready as one file', async () => {
    let name = '';
    let saved: Blob | undefined;
    spyOn(URL, 'createObjectURL').and.callFake(blob => { saved = blob as Blob; return 'blob:x'; });
    spyOn(HTMLAnchorElement.prototype, 'click').and.callFake(function (this: HTMLAnchorElement) { name = this.download; });
    listen.audioOf = async (_: IStory, one: IStoryScene) => new Blob([`<${one.id}>`]);
    show(story([scene(1, 'voiced'), scene(2, 'written'), scene(3, 'voiced')], { title: 'Play: one/two' }));
    await page.download();
    expect(name).toBe('Play one two.mp3');
    expect(await saved!.text()).toBe('<1><3>');
    expect(page.saving).toBeFalse();
  });

  it('plays a take that was picked', async () => {
    const line = (start: number) => ({ speaker: 'Ann', text: 'Hi.', start });
    const picked = scene(1, 'voiced', { lines: [line(0), line(4)], parts: [{ ...refused, key: 'new', first: 1, last: 1, status: 'ready' }] });
    api.changeStoryScene.and.resolveTo(story([picked]));
    show(story([scene(1, 'voiced')]));
    await page.changeScene(page.story!.scenes[0], { take: { part: 'old', take: 'new' } });
    expect(listen.start).toHaveBeenCalledOnceWith(page.story, 1, 4);
  });

  it('gives somebody another voice, which can go back right away', async () => {
    const change = { id: 5, messageId: null, takenBack: false, title: false, notes: false, voices: ['Ann'], scenes: [], since: { scenes: [], texts: [], all: false, whole: false } };
    const after = story([scene(1, 'written')], { changes: [change] });
    api.changeStoryCast.and.resolveTo(after);
    api.turnStoryBack.and.resolveTo(story([scene(1, 'voiced')]));
    const undo = new Subject<void>();
    snackBar.open.and.returnValue({ onAction: () => undo });
    show(story([scene(1, 'voiced')]));
    await page.recast({ name: 'Ann', voice: 'v1' });
    expect(api.changeStoryCast).toHaveBeenCalledOnceWith('c1', { name: 'Ann', voice: 'v1' });
    expect(snackBar.open.calls.mostRecent().args.slice(0, 2)).toEqual(['story.cast.changed Ann', 'story.undo']);
    undo.next();
    await Promise.resolve();
    expect(api.turnStoryBack).toHaveBeenCalledOnceWith('c1', 5);
  });

  it('gives a character the same color in every scene', () => {
    const line = (speaker: string) => ({ speaker, text: 'Hi.' });
    const told = story([
      scene(1, 'written', { lines: [line('Narrator'), line('Ann'), line('Ben')] }),
      scene(2, 'written', { lines: [line('Ben'), line('Narrator'), line('Ann')] })
    ]);
    expect(shownLines(sceneScript(told.scenes[1], told)).map(l => l.color)).toEqual([2, 0, 1]);
  });
});
