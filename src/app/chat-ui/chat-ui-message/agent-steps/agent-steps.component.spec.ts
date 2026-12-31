import { IAgentStep } from '../../../data/models/message.model';
import { AgentStepsComponent } from './agent-steps.component';

describe('AgentStepsComponent', () => {
  const translate = { instant: (key: string, values?: object) => values ? `${key} ${JSON.stringify(values)}` : key };
  const steps = new AgentStepsComponent(translate as any, { isGuest: false } as any, {} as any);
  const step = (more: Partial<IAgentStep>): IAgentStep =>
    ({ id: 's', type: 'observation', title: '', content: '', timestamp: 1, ...more }) as IAgentStep;

  it('says in the user\'s language how far a story\'s builder is', () => {
    const progress = { what: 'Scenes written', done: 3, of: 9 };
    const writing = step({ title: 'Scenes written: 3 of 9', metadata: { progress } });
    expect(steps.stepTitle(writing)).toBe(`story.builder.progress.written ${JSON.stringify(progress)}`);
    expect(steps.getStepIcon(writing)).toBe('hourglass_top');
    expect(steps.getStepIcon(step({ metadata: { progress: { ...progress, done: 9 } } }))).toBe('check_circle');
    // From a newer server
    expect(steps.stepTitle(step({ title: 'Lines cut: 1 of 2', metadata: { progress: { what: 'Lines cut', done: 1, of: 2 } } })))
      .toBe('Lines cut: 1 of 2');
  });

  it('names the tools of the builder, and shows other steps as they are', () => {
    expect(steps.stepTitle(step({ type: 'tool_call', title: 'Write scenes' }))).toBe('story.builder.steps.write');
    expect(steps.stepTitle(step({ title: 'Something', metadata: { a: 1 } }))).toBe('Something');
    expect(steps.getStepIcon(step({}))).toBe('visibility');
  });
});
