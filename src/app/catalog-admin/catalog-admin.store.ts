import { Injectable } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { BehaviorSubject } from 'rxjs';
import { TranslateService } from '@ngx-translate/core';
import { ApiService } from '../services/api.service';
import { CatalogService } from '../services/catalog.service';
import {
  ICatalogFile,
  IFetchedModel,
  IFetchModelsResponse,
  IImportResult,
  IModelCreate,
  IModelOut,
  IModelTestResult,
  IModelUpdate,
  IPersonaCreate,
  IPersonaOut,
  IPersonaUpdate,
  IProviderOut,
  ISkillCreate,
  ISkillImportResult,
  ISkillOut,
  ISkillUpdate,
  IToolStatus,
  OPT_IN_TOOL_GROUPS,
  REQUIRED_TOOL_GROUPS,
  TOOL_GROUPS
} from '../data/models/catalog.model';
import { IMcpConfig, IMcpConnectResult, IMcpServerCreate, IMcpServerOut, IMcpServerUpdate, IMcpTestResult } from '../data/models/mcp.model';
import { describeHttpError } from './catalog-admin.utils';

export type AdminLoadState = 'loading' | 'ready' | 'forbidden' | 'error';

/**
 * State of the Agents page: providers (read-only, configured on the server), models and
 * personas as the admin API returns them, the tool groups, the MCP servers and the skills of
 * the agents, plus the write operations. After every change the lists are reloaded, and so is the public
 * catalog the pickers use.
 */
@Injectable()
export class CatalogAdminStore {
  readonly providers$ = new BehaviorSubject<IProviderOut[]>([]);
  readonly models$ = new BehaviorSubject<IModelOut[]>([]);
  readonly personas$ = new BehaviorSubject<IPersonaOut[]>([]);
  readonly tools$ = new BehaviorSubject<IToolStatus[]>([]);
  readonly mcpServers$ = new BehaviorSubject<IMcpServerOut[]>([]);
  readonly mcpConfig$ = new BehaviorSubject<IMcpConfig | null>(null);  // null: not known
  readonly mcpError$ = new BehaviorSubject<string | null>(null);  // The MCP servers could not be loaded
  readonly skills$ = new BehaviorSubject<ISkillOut[]>([]);
  readonly skillsError$ = new BehaviorSubject<string | null>(null);  // The skills could not be loaded
  readonly state$ = new BehaviorSubject<AdminLoadState>('loading');
  readonly loadError$ = new BehaviorSubject<string | null>(null);

  constructor(
    private api: ApiService,
    private catalog: CatalogService,
    private translate: TranslateService
  ) {}

  get providers(): IProviderOut[] {
    return this.providers$.value;
  }

  get models(): IModelOut[] {
    return this.models$.value;
  }

  get personas(): IPersonaOut[] {
    return this.personas$.value;
  }

  get tools(): IToolStatus[] {
    return this.tools$.value;
  }

  get mcpServers(): IMcpServerOut[] {
    return this.mcpServers$.value;
  }

  get mcpConfig(): IMcpConfig | null {
    return this.mcpConfig$.value;
  }

  get skills(): ISkillOut[] {
    return this.skills$.value;
  }

  async loadAll(): Promise<void> {
    this.state$.next('loading');
    this.loadError$.next(null);
    try {
      const [providers, models, personas, tools] = await Promise.all([
        this.api.getAdminProviders(),
        this.api.getAdminModels(),
        this.api.getAdminPersonas(),
        this.loadTools(),
        this.loadMcp(),
        this.loadSkills()
      ]);
      this.providers$.next(providers ?? []);
      this.models$.next(models ?? []);
      this.personas$.next(personas ?? []);
      this.tools$.next(tools);
      this.state$.next('ready');
    } catch (error) {
      if (error instanceof HttpErrorResponse && (error.status === 401 || error.status === 403)) {
        this.state$.next('forbidden');
      } else {
        this.loadError$.next(describeHttpError(error, this.translate));
        this.state$.next('error');
      }
    }
  }

  /**
   * The tool groups the server offers. A failed request doesn't block the page: all groups are
   * then listed as available (the server only gives an agent the tools it has).
   */
  private async loadTools(): Promise<IToolStatus[]> {
    try {
      const tools = await this.api.getAdminTools();
      if (Array.isArray(tools) && tools.length > 0) return tools;
    } catch (error) {
      console.warn('Tool groups could not be loaded:', error);
    }
    return TOOL_GROUPS.map(id => ({ id, available: true, reason: null, optIn: OPT_IN_TOOL_GROUPS.includes(id),
                                    requires: REQUIRED_TOOL_GROUPS[id] ?? null }));
  }

  /**
   * The MCP servers and what the configuration allows. A failure doesn't block the page: the
   * section says so, and the agents keep the servers they have.
   */
  private async loadMcp(): Promise<void> {
    const [config, servers] = await Promise.allSettled([this.api.getMcpConfig(), this.api.getAdminMcpServers()]);
    this.mcpConfig$.next(config.status === 'fulfilled' ? config.value : null);
    if (servers.status === 'fulfilled') {
      this.mcpServers$.next(servers.value ?? []);
      this.mcpError$.next(null);
    } else {
      console.warn('MCP servers could not be loaded:', servers.reason);
      this.mcpServers$.next([]);
      this.mcpError$.next(describeHttpError(servers.reason, this.translate));
    }
  }

  /** The skills (docs/skills.md). A failure doesn't block the page: the section says so. */
  private async loadSkills(): Promise<void> {
    try {
      this.skills$.next(await this.api.getAdminSkills() ?? []);
      this.skillsError$.next(null);
    } catch (error) {
      console.warn('Skills could not be loaded:', error);
      this.skillsError$.next(describeHttpError(error, this.translate));
    }
  }

  private async reload(lists: Array<'providers' | 'models' | 'personas'>): Promise<void> {
    const tasks: Promise<void>[] = [];
    if (lists.includes('providers')) {
      tasks.push(this.api.getAdminProviders().then(p => this.providers$.next(p ?? [])));
    }
    if (lists.includes('models')) {
      tasks.push(this.api.getAdminModels().then(m => this.models$.next(m ?? [])));
    }
    if (lists.includes('personas')) {
      tasks.push(this.api.getAdminPersonas().then(p => this.personas$.next(p ?? [])));
    }
    await Promise.all(tasks);
    // The pickers show the public view of the catalog
    this.catalog.refresh();
  }

  // Providers (read-only)

  fetchProviderModels(id: number): Promise<IFetchModelsResponse> {
    return this.api.fetchProviderModels(id);
  }

  /**
   * Add models picked from a provider's model list, with default settings, below the existing ones
   * (higher sort orders come first), so the first model, the default, stays as it is.
   */
  async addFetchedModels(provider: IProviderOut, fetched: IFetchedModel[]): Promise<{ added: number; errors: string[] }> {
    const errors: string[] = [];
    let added = 0;
    const below = Math.min(fetched.length * 10, ...this.models.map(m => m.sortOrder));
    for (const [index, model] of fetched.entries()) {
      const create: IModelCreate = {
        providerId: provider.id,
        displayName: model.id,
        modelId: model.id,
        supportsTools: true,
        supportsVision: false,
        supportsAudio: false,
        reasoning: 'none',
        reasoningPassback: false,
        contextWindow: model.contextWindow ?? null,
        isAuxiliary: false,
        availableToGuests: false,
        enabled: true,
        sortOrder: below - (index + 1) * 10
      };
      try {
        await this.api.createModel(create);
        added++;
      } catch (error) {
        errors.push(`${model.id}: ${describeHttpError(error, this.translate)}`);
      }
    }
    await this.reload(['providers', 'models']);
    return { added, errors };
  }

  // Models

  async saveModel(id: number | null, data: IModelCreate | IModelUpdate): Promise<IModelOut> {
    const saved = id === null
      ? await this.api.createModel(data as IModelCreate)
      : await this.api.updateModel(id, data as IModelUpdate);
    await this.reload(['providers', 'models']);
    return saved;
  }

  /** Flip a switch in the list (enabled, guests) without opening the dialog. */
  async updateModelFlags(model: IModelOut, changes: Pick<IModelUpdate, 'enabled' | 'availableToGuests' | 'isAuxiliary'>): Promise<void> {
    const updated = await this.api.updateModel(model.id, changes);
    this.models$.next(this.models.map(m => (m.id === model.id ? { ...m, ...updated } : m)));
    this.catalog.refresh();
  }

  /** The model of the background tasks, as the server picks it: the first enabled one that is marked. */
  auxiliaryModel(models = this.models): IModelOut | null {
    return models.filter(m => m.isAuxiliary && m.enabled).sort((a, b) => b.sortOrder - a.sortOrder)[0] ?? null;
  }

  /** Mark one model as the auxiliary model and no other; null: none, the server's settings decide. */
  async setAuxiliaryModel(id: number | null): Promise<void> {
    // The new one first, so there is one at any time
    const marked = this.models.filter(m => m.isAuxiliary && m.id !== id);
    const chosen = this.models.find(m => m.id === id);
    if (chosen && !chosen.isAuxiliary) await this.updateModelFlags(chosen, { isAuxiliary: true });
    for (const model of marked) await this.updateModelFlags(model, { isAuxiliary: false });
  }

  async deleteModel(id: number): Promise<void> {
    await this.api.deleteModel(id);
    await this.reload(['providers', 'models', 'personas']);
  }

  testModel(id: number): Promise<IModelTestResult> {
    return this.api.testModel(id);
  }

  // Personas

  async savePersona(id: number | null, data: IPersonaCreate | IPersonaUpdate): Promise<IPersonaOut> {
    const saved = id === null
      ? await this.api.createPersona(data as IPersonaCreate)
      : await this.api.updatePersona(id, data as IPersonaUpdate);
    // The skills list the agents that have them
    await Promise.all([this.reload(['personas']), this.loadSkills()]);
    return saved;
  }

  async deletePersona(id: number): Promise<void> {
    await this.api.deletePersona(id);
    await Promise.all([this.reload(['personas']), this.loadSkills()]);
  }

  /** A name for a copy that no other persona has yet ("Name (copy)", "Name (copy 2)", ...). */
  copyName(name: string): string {
    const taken = new Set(this.personas.map(p => p.name.trim().toLowerCase()));
    for (let n = 1; ; n++) {
      const candidate = n === 1
        ? this.translate.instant('catalog.admin.personas.copyName', { name })
        : this.translate.instant('catalog.admin.personas.copyNameN', { name, n });
      if (!taken.has(candidate.trim().toLowerCase())) return candidate;
    }
  }

  // MCP servers of the agents

  async saveMcpServer(id: number | null, data: IMcpServerCreate | IMcpServerUpdate): Promise<IMcpServerOut> {
    const saved = id === null
      ? await this.api.createAdminMcpServer(data as IMcpServerCreate)
      : await this.api.updateAdminMcpServer(id, data as IMcpServerUpdate);
    this.replaceMcpServer(saved);
    await this.loadMcp();
    return saved;
  }

  /** Flip a switch in the list, or save the tool selection, without opening the dialog. */
  async updateMcpServer(server: IMcpServerOut, changes: IMcpServerUpdate): Promise<IMcpServerOut> {
    const updated = await this.api.updateAdminMcpServer(server.id, changes);
    this.replaceMcpServer(updated);
    return updated;
  }

  /** Deleting a server removes its slug from the agents, so they are reloaded too. */
  async deleteMcpServer(id: number): Promise<void> {
    await this.api.deleteAdminMcpServer(id);
    await Promise.all([this.loadMcp(), this.reload(['personas'])]);
  }

  testMcpServer(id: number): Promise<IMcpTestResult> {
    return this.api.testMcpServer(id);
  }

  /** Starts the admin's own OAuth sign-in to a server (every user signs in with their own account). */
  connectMcpServer(id: number): Promise<IMcpConnectResult> {
    return this.api.connectMcpServer(id);
  }

  async disconnectMcpServer(server: IMcpServerOut): Promise<void> {
    await this.api.disconnectMcpServer(server.id);
    this.replaceMcpServer({ ...server, connected: false });
  }

  private replaceMcpServer(server: IMcpServerOut): void {
    const known = this.mcpServers.some(s => s.id === server.id);
    this.mcpServers$.next(known
      ? this.mcpServers.map(s => (s.id === server.id ? { ...s, ...server } : s))
      : [...this.mcpServers, server]);
  }

  // Skills of the agents (docs/skills.md)

  /** Renaming a skill changes it in the agents' lists, so they are reloaded too. */
  async saveSkill(id: number | null, data: ISkillCreate | ISkillUpdate): Promise<ISkillOut> {
    const saved = id === null
      ? await this.api.createSkill(data as ISkillCreate)
      : await this.api.updateSkill(id, data as ISkillUpdate);
    await Promise.all([this.loadSkills(), this.reload(['personas'])]);
    return saved;
  }

  /** Flip the switch in the list without opening the dialog. */
  async setSkillEnabled(skill: ISkillOut, enabled: boolean): Promise<void> {
    const updated = await this.api.updateSkill(skill.id, { enabled });
    this.skills$.next(this.skills.map(s => (s.id === skill.id ? updated : s)));
  }

  /** Deleting a skill takes it off the agents, so they are reloaded too. */
  async deleteSkill(id: number): Promise<void> {
    await this.api.deleteSkill(id);
    await Promise.all([this.loadSkills(), this.reload(['personas'])]);
  }

  /** One SKILL.md file; the list is reloaded by the caller once all files are in (reloadSkills()). */
  importSkill(text: string, replace: boolean): Promise<ISkillImportResult> {
    return this.api.importSkill(text, replace);
  }

  reloadSkills(): Promise<void> {
    return this.loadSkills();
  }

  exportSkill(id: number): Promise<string> {
    return this.api.exportSkill(id);
  }

  // Import and export

  exportCatalog(): Promise<ICatalogFile> {
    return this.api.exportCatalog();
  }

  async importCatalog(file: ICatalogFile): Promise<IImportResult> {
    const result = await this.api.importCatalog(file);
    // Providers aren't imported, but their model counts change; the file may hold MCP servers and skills
    await Promise.all([this.reload(['providers', 'models', 'personas']), this.loadMcp(), this.loadSkills()]);
    return result;
  }
}
