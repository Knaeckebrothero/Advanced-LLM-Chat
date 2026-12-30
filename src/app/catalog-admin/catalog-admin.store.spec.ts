import { TranslateService } from '@ngx-translate/core';
import { IModelOut } from '../data/models/catalog.model';
import { ApiService } from '../services/api.service';
import { CatalogService } from '../services/catalog.service';
import { CatalogAdminStore } from './catalog-admin.store';

const model = (id: number, changes: Partial<IModelOut> = {}) =>
  ({ id, displayName: `Model ${id}`, enabled: true, isAuxiliary: false, sortOrder: 0, ...changes }) as IModelOut;

describe('CatalogAdminStore: the auxiliary model', () => {
  let api: jasmine.SpyObj<ApiService>;
  let store: CatalogAdminStore;

  beforeEach(() => {
    api = jasmine.createSpyObj<ApiService>('ApiService', ['updateModel']);
    api.updateModel.and.callFake(async (id, changes) => ({ ...store.models.find(m => m.id === id)!, ...changes }) as IModelOut);
    store = new CatalogAdminStore(
      api, jasmine.createSpyObj<CatalogService>('CatalogService', ['refresh']),
      jasmine.createSpyObj<TranslateService>('TranslateService', ['instant'])
    );
  });

  it('should be the first enabled model that is marked, as on the server', () => {
    store.models$.next([
      model(1, { isAuxiliary: true, sortOrder: 90, enabled: false }), model(2, { isAuxiliary: true, sortOrder: 10 }),
      model(3, { isAuxiliary: true, sortOrder: 20 }), model(4, { sortOrder: 80 })
    ]);
    expect(store.auxiliaryModel()?.id).toBe(3);
    expect(store.auxiliaryModel([model(4)])).toBeNull();
  });

  it('should mark the picked model first and then take the mark from the others', async () => {
    store.models$.next([model(1, { isAuxiliary: true }), model(2), model(3, { isAuxiliary: true })]);
    await store.setAuxiliaryModel(2);
    expect(api.updateModel.calls.allArgs()).toEqual([
      [2, { isAuxiliary: true }], [1, { isAuxiliary: false }], [3, { isAuxiliary: false }]
    ]);
    expect(store.models.filter(m => m.isAuxiliary).map(m => m.id)).toEqual([2]);

    await store.setAuxiliaryModel(null);
    expect(store.auxiliaryModel()).toBeNull();
  });
});
