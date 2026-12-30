import { Component } from '@angular/core';
import { AsyncPipe } from '@angular/common';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSlideToggleChange, MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { combineLatest, map, Observable } from 'rxjs';
import { IModelOut, IModelTestResult, IProviderOut, IPublicModel } from '../data/models/catalog.model';
import { PrivacyBadgeComponent } from '../components/catalog/privacy-badge.component';
import { ModelCapabilitiesComponent } from '../components/catalog/model-capabilities.component';
import { ModelSelectComponent } from '../components/catalog/model-select.component';
import { CatalogAdminStore } from './catalog-admin.store';
import { CatalogAdminDialogs } from './catalog-admin-dialogs';
import { ModelDialogComponent, ModelDialogData } from './model-dialog.component';
import {
  FetchModelsDialogComponent,
  FetchModelsDialogData,
  FetchModelsDialogResult
} from './fetch-models-dialog.component';
import { describeHttpError } from './catalog-admin.utils';

interface ProviderModels {
  provider: IProviderOut | null;  // null: the provider is gone (shouldn't happen, models are deleted with it)
  name: string;
  models: IModelOut[];
}

interface TestState {
  running: boolean;
  result?: IModelTestResult;
}

/**
 * Models grouped by provider, with quick switches, a smoke test and the edit dialog.
 * Each group starts with its provider (read-only: providers and their keys are configured on
 * the server) and offers the provider's model list to add models from.
 */
@Component({
  selector: 'app-models-tab',
  standalone: true,
  imports: [
    AsyncPipe,
    MatButtonModule,
    MatIconModule,
    MatProgressSpinnerModule,
    MatSlideToggleModule,
    MatTooltipModule,
    TranslateModule,
    PrivacyBadgeComponent,
    ModelCapabilitiesComponent,
    ModelSelectComponent
  ],
  template: `
    <div class="section-header">
      <div class="section-heading">
        <h2 class="section-title">{{ 'catalog.admin.models.title' | translate }}</h2>
        <p class="section-intro">{{ 'catalog.admin.models.intro' | translate }}</p>
      </div>
      <div class="section-actions">
        <button mat-flat-button color="primary" type="button" (click)="add()"
                [disabled]="store.providers.length === 0">
          <mat-icon>add</mat-icon>
          {{ 'catalog.admin.models.add' | translate }}
        </button>
      </div>
    </div>

    <p class="server-hint">
      <mat-icon aria-hidden="true">dns</mat-icon>
      <span>{{ 'catalog.admin.providers.serverHint' | translate }}</span>
    </p>

    @if (auxiliary$ | async; as auxiliary) {
      @if (auxiliary.models.length > 0) {
        <div class="auxiliary-model">
          <div>
            <h3>{{ 'catalog.admin.fields.isAuxiliary' | translate }}</h3>
            <p>{{ 'catalog.admin.models.auxiliaryHint' | translate }}</p>
          </div>
          <app-model-select variant="field" [models]="auxiliary.models" [selectedId]="auxiliary.selectedId"
                            [automaticLabel]="'catalog.admin.models.auxiliaryNone' | translate"
                            [automaticHint]="'catalog.admin.models.auxiliaryNoneHint' | translate"
                            (selectedChange)="setAuxiliary($event)"></app-model-select>
        </div>
      }
    }

    @if (groups$ | async; as groups) {
      @for (group of groups; track group.name) {
        <section class="group" [attr.aria-label]="group.name">
          <div class="provider-bar">
            <div class="provider-info">
              <div class="item-title-row">
                <h3 class="provider-name">{{ group.name }}</h3>
                @if (group.provider) {
                  <app-privacy-badge [tier]="group.provider.privacyTier"></app-privacy-badge>
                  @if (!group.provider.enabled) {
                    <span class="state-tag">{{ 'catalog.admin.providerDisabled' | translate }}</span>
                  }
                }
              </div>
              <div class="item-meta">
                @if (group.provider; as provider) {
                  @if (provider.apiKeyEnv) {
                    <span class="key-state" [class.key-state--missing]="!provider.apiKeySet">
                      <mat-icon aria-hidden="true">{{ provider.apiKeySet ? 'key' : 'key_off' }}</mat-icon>
                      <span class="mono">{{ provider.apiKeyEnv }}</span>
                      <span>{{ (provider.apiKeySet ? 'catalog.admin.providers.keySet' : 'catalog.admin.providers.keyMissing') | translate }}</span>
                    </span>
                  } @else {
                    <span class="key-state key-state--none">
                      <mat-icon aria-hidden="true">key_off</mat-icon>
                      <span>{{ 'catalog.admin.providers.keyNone' | translate }}</span>
                    </span>
                  }
                }
                <span>{{ 'catalog.admin.providers.modelCount' | translate: { count: group.models.length } }}</span>
              </div>
            </div>
            @if (group.provider; as provider) {
              <div class="provider-actions">
                <button mat-stroked-button type="button" (click)="fetchModels(provider)">
                  <mat-icon>cloud_download</mat-icon>
                  {{ 'catalog.admin.providers.fetchModels' | translate }}
                </button>
                <button mat-icon-button type="button" (click)="add(provider)"
                        [matTooltip]="'catalog.admin.models.addTo' | translate: { provider: group.name }"
                        [attr.aria-label]="'catalog.admin.models.addTo' | translate: { provider: group.name }">
                  <mat-icon>add</mat-icon>
                </button>
              </div>
            }
          </div>

          @if (group.models.length === 0) {
            <p class="group-empty">{{ 'catalog.admin.models.groupEmpty' | translate }}</p>
          }

          <div class="item-list">
            @for (model of group.models; track model.id) {
              <div class="item-card" [class.is-disabled]="!model.enabled">
                <div class="item-main">
                  <div class="item-title-row">
                    <span class="item-title">{{ model.displayName }}</span>
                    <app-privacy-badge [tier]="model.effectivePrivacyTier"></app-privacy-badge>
                    <app-model-capabilities [supportsTools]="model.supportsTools"
                                            [supportsVision]="model.supportsVision"
                                            [supportsAudio]="!!model.supportsAudio"
                                            [reasoning]="model.reasoning"></app-model-capabilities>
                    @if (model.isAuxiliary) {
                      <span class="state-tag state-tag--accent"
                            [matTooltip]="'catalog.admin.models.auxiliaryHint' | translate">
                        {{ 'catalog.admin.models.auxiliary' | translate }}
                      </span>
                    }
                  </div>
                  <div class="item-meta">
                    <span class="mono">{{ model.modelId }}</span>
                    @if (model.contextWindow) {
                      <span>{{ 'catalog.admin.models.context' | translate: { tokens: formatCount(model.contextWindow) } }}</span>
                    }
                    @if (priceText(model); as price) {
                      <span>{{ price }}</span>
                    }
                    <span [matTooltip]="'catalog.admin.fields.sortOrder' | translate">#{{ model.sortOrder }}</span>
                  </div>
                  @if (model.description) {
                    <p class="item-description">{{ model.description }}</p>
                  }
                </div>

                <div class="item-controls">
                  <div class="item-toggles">
                    <!-- The accessible names include the model: a screen reader hears many "Enabled" switches -->
                    <mat-slide-toggle [checked]="model.enabled"
                                      [aria-label]="('catalog.admin.fields.enabled' | translate) + ': ' + model.displayName"
                                      (change)="setFlag(model, 'enabled', $event)">
                      {{ 'catalog.admin.fields.enabled' | translate }}
                    </mat-slide-toggle>
                    <mat-slide-toggle [checked]="model.availableToGuests"
                                      [aria-label]="('catalog.admin.fields.guests' | translate) + ': ' + model.displayName"
                                      (change)="setFlag(model, 'availableToGuests', $event)">
                      {{ 'catalog.admin.fields.guests' | translate }}
                    </mat-slide-toggle>
                  </div>
                  <div class="item-actions">
                    <button mat-icon-button type="button" (click)="test(model)"
                            [disabled]="tests[model.id]?.running"
                            [matTooltip]="'catalog.admin.models.test' | translate"
                            [attr.aria-label]="('catalog.admin.models.test' | translate) + ': ' + model.displayName">
                      @if (tests[model.id]?.running) {
                        <mat-spinner diameter="18"></mat-spinner>
                      } @else {
                        <mat-icon>play_circle</mat-icon>
                      }
                    </button>
                    <button mat-icon-button type="button" (click)="edit(model)"
                            [matTooltip]="'catalog.common.edit' | translate"
                            [attr.aria-label]="('catalog.common.edit' | translate) + ': ' + model.displayName">
                      <mat-icon>edit</mat-icon>
                    </button>
                    <button mat-icon-button type="button" class="danger-action" (click)="remove(model)"
                            [matTooltip]="'catalog.common.delete' | translate"
                            [attr.aria-label]="('catalog.common.delete' | translate) + ': ' + model.displayName">
                      <mat-icon>delete_outline</mat-icon>
                    </button>
                  </div>
                </div>

                @if (tests[model.id]?.result; as result) {
                  <div class="test-result" role="status"
                       [class.test-result--ok]="result.ok"
                       [class.test-result--failed]="!result.ok">
                    <mat-icon aria-hidden="true">{{ result.ok ? 'check_circle' : 'error_outline' }}</mat-icon>
                    <span>
                      <span class="test-status">{{ (result.ok ? 'catalog.admin.models.testOk' : 'catalog.admin.models.testFailed') | translate: { ms: formatCount(result.latencyMs) } }}</span>
                      @if (result.reply) {
                        <span class="test-reply">“{{ result.reply }}”</span>
                      }
                      @if (result.error) {
                        <span class="test-error">{{ result.error }}</span>
                      }
                    </span>
                  </div>
                }
              </div>
            }
          </div>
        </section>
      } @empty {
        <div class="empty-state">
          <mat-icon aria-hidden="true">dns</mat-icon>
          <p>{{ 'catalog.admin.models.emptyNoProviders' | translate }}</p>
        </div>
      }
    }
  `,
  styleUrls: ['./catalog-admin-list.scss']
})
export class ModelsTabComponent {
  groups$: Observable<ProviderModels[]>;
  /** The models to pick the auxiliary model from, and the one that is it. */
  auxiliary$: Observable<{ models: IPublicModel[]; selectedId: number | null }>;
  tests: Record<number, TestState | undefined> = {};

  constructor(
    public store: CatalogAdminStore,
    private dialogs: CatalogAdminDialogs,
    private translate: TranslateService
  ) {
    this.groups$ = combineLatest([this.store.providers$, this.store.models$]).pipe(
      map(([providers, models]) => {
        const sorted = [...models].sort((a, b) => b.sortOrder - a.sortOrder || a.displayName.localeCompare(b.displayName));
        const groups: ProviderModels[] = providers.map(provider => ({
          provider,
          name: provider.name,
          models: sorted.filter(m => m.providerId === provider.id)
        }));
        const known = new Set(providers.map(p => p.id));
        const orphans = sorted.filter(m => !known.has(m.providerId));
        if (orphans.length > 0) {
          groups.push({ provider: null, name: orphans[0].providerName, models: orphans });
        }
        return groups.filter(g => g.models.length > 0 || g.provider !== null);
      })
    );
    this.auxiliary$ = this.store.models$.pipe(
      map(models => ({
        models: models.filter(m => m.enabled).sort((a, b) => b.sortOrder - a.sortOrder)
          .map(m => ({ ...m, privacyTier: m.effectivePrivacyTier })),
        selectedId: this.store.auxiliaryModel(models)?.id ?? null
      }))
    );
  }

  async setAuxiliary(id: number | null): Promise<void> {
    try {
      await this.store.setAuxiliaryModel(id);
    } catch (error) {
      this.dialogs.notifyError(error);
    }
  }

  formatCount(value: number): string {
    return new Intl.NumberFormat(this.translate.currentLang || 'en').format(value);
  }

  priceText(model: IModelOut): string | null {
    if (model.inputPricePerMtok == null && model.outputPricePerMtok == null) return null;
    const format = (value: number | null | undefined) => {
      if (value == null) return '–';
      try {
        return new Intl.NumberFormat(this.translate.currentLang || 'en', {
          style: 'currency', currency: model.currency, maximumFractionDigits: 3
        }).format(value);
      } catch {
        return `${value} ${model.currency}`;
      }
    };
    const cached = model.cachedInputPricePerMtok;
    return this.translate.instant(cached == null ? 'catalog.admin.models.price' : 'catalog.admin.models.priceCached', {
      input: format(model.inputPricePerMtok),
      cached: format(cached),
      output: format(model.outputPricePerMtok)
    });
  }

  async add(provider?: IProviderOut): Promise<void> {
    const saved = await this.dialogs.open<ModelDialogComponent, ModelDialogData, IModelOut>(
      ModelDialogComponent, { model: null, providers: this.store.providers, providerId: provider?.id }
    );
    if (saved) this.dialogs.notify('catalog.admin.models.saved', { name: saved.displayName });
  }

  async fetchModels(provider: IProviderOut): Promise<void> {
    const result = await this.dialogs.open<FetchModelsDialogComponent, FetchModelsDialogData, FetchModelsDialogResult>(
      FetchModelsDialogComponent, { provider }
    );
    if (result) {
      this.dialogs.notify('catalog.admin.fetch.addedCount', { count: result.added });
      if (result.errors.length > 0) this.dialogs.notifyError(new Error(result.errors.join('\n')));
    }
  }

  async edit(model: IModelOut): Promise<void> {
    const saved = await this.dialogs.open<ModelDialogComponent, ModelDialogData, IModelOut>(
      ModelDialogComponent, { model, providers: this.store.providers }
    );
    if (saved) this.dialogs.notify('catalog.admin.models.saved', { name: saved.displayName });
  }

  async setFlag(model: IModelOut, flag: 'enabled' | 'availableToGuests', change: MatSlideToggleChange): Promise<void> {
    try {
      await this.store.updateModelFlags(model, { [flag]: change.checked });
    } catch (error) {
      this.dialogs.notifyError(error);
      change.source.checked = !change.checked;  // Flip the switch back
    }
  }

  async test(model: IModelOut): Promise<void> {
    this.tests[model.id] = { running: true };
    try {
      const result = await this.store.testModel(model.id);
      this.tests[model.id] = { running: false, result };
    } catch (error) {
      this.tests[model.id] = {
        running: false,
        result: { ok: false, latencyMs: 0, error: describeHttpError(error, this.translate) }
      };
    }
  }

  async remove(model: IModelOut): Promise<void> {
    const confirmed = await this.dialogs.confirm({
      title: this.dialogs.t('catalog.admin.models.deleteTitle', { name: model.displayName }),
      message: this.dialogs.t('catalog.admin.models.deleteMessage'),
      confirmLabel: this.dialogs.t('catalog.common.delete'),
      danger: true
    });
    if (!confirmed) return;
    try {
      await this.store.deleteModel(model.id);
      this.dialogs.notify('catalog.admin.deleted', { name: model.displayName });
    } catch (error) {
      this.dialogs.notifyError(error);
    }
  }
}
