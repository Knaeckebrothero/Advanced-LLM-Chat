// Components
import { ChatUiComponent } from './chat-ui/chat-ui.component';
import { SideChatPanelComponent } from './chat-ui/side-chat-panel/side-chat-panel.component';
import { ChatUiMessageComponent } from './chat-ui/chat-ui-message/chat-ui-message.component';
import { SettingsComponent } from './settings/settings.component';
import { settingsDialogGuard } from './settings/settings-dialog';
import { StatusBarComponent } from './status-bar/status-bar.component';
import { AuthCallbackComponent } from './auth/auth-callback/auth-callback.component';
import { AuthGuard } from './auth/auth.guard';
import { LoginComponent } from './login/login.component';
import { ChatUiInputfieldComponent } from './chat-ui/chat-ui-inputfield/chat-ui-inputfield.component';
import { AudioMessageComponent } from './components/audio-message/audio-message.component';
import { AgentStepsComponent } from './chat-ui/chat-ui-message/agent-steps/agent-steps.component';
import { ElicitationCardComponent } from './chat-ui/chat-ui-message/agent-steps/elicitation-card/elicitation-card.component';
import { AnswerFilesComponent } from './chat-ui/chat-ui-message/answer-files/answer-files.component';
import { SpeechPlayerComponent } from './chat-ui/chat-ui-message/speech-player/speech-player.component';
import { FileTileComponent } from './components/file-tile/file-tile.component';
import { ChatUiSummaryComponent } from './chat-ui/chat-ui-summary/chat-ui-summary.component';
import { SystemPromptComponent } from './chat-ui/system-prompt/system-prompt.component';
import { ModelPickerComponent } from './chat-ui/model-picker/model-picker.component';
import { ModelSelectComponent } from './components/catalog/model-select.component';
import { adminGuard } from './auth/admin.guard';
import { memberGuard } from './auth/member.guard';
import { knowledgeBaseMatcher } from './knowledge-base/knowledge-base.route';

// Services
import { AuthService } from './auth/auth.service';
import { ConversationComponent } from './sidebar/conversation/conversation.component';


// Angular Material
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatListModule } from '@angular/material/list';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatCardModule } from '@angular/material/card';
import { MatDialogModule } from '@angular/material/dialog';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatMenuModule } from '@angular/material/menu';

// Default
import { inject, isDevMode, NgModule, provideAppInitializer } from '@angular/core';
import { BrowserModule } from '@angular/platform-browser';
import { AppComponent } from './app.component';
import { ServiceWorkerModule } from '@angular/service-worker';
import { BrowserAnimationsModule } from '@angular/platform-browser/animations';
import { provideHttpClient, withInterceptorsFromDi, HTTP_INTERCEPTORS, HttpClient } from '@angular/common/http';
import { FormsModule, ReactiveFormsModule } from '@angular/forms';
import { RouterModule, Routes } from '@angular/router';
import { SidebarComponent } from "./sidebar/sidebar.component";
import { ListenBarComponent } from './components/listen/listen-bar.component';
import { CommonModule } from '@angular/common';
import { AuthInterceptor } from './auth/auth.interceptor';
import { FamilyModeInterceptor } from './services/family-mode.interceptor';
import { TranslateLoader, TranslateModule } from "@ngx-translate/core";
import { TranslateHttpLoader } from "@ngx-translate/http-loader";
import { MarkdownModule, MARKED_OPTIONS } from 'ngx-markdown';


// Routes
const routes: Routes = [
  { path: 'login', component: LoginComponent },
  { path: '', component: ChatUiComponent, canActivate: [AuthGuard] },
  // Settings is a dialog: the link opens it over the current page (over the chat on a fresh start)
  { path: 'settings', canActivate: [settingsDialogGuard], children: [] },
  // Agents, models and the catalog file, for admins; loaded on demand
  {
    path: 'agents',
    loadComponent: () => import('./catalog-admin/catalog-admin.component').then(m => m.CatalogAdminComponent),
    canActivate: [AuthGuard, adminGuard]
  },
  { path: 'admin/catalog', redirectTo: 'agents' },
  // The knowledge base of a signed-in user: /knowledge-base and /knowledge-base/<slug>, loaded on demand
  {
    matcher: knowledgeBaseMatcher,
    loadComponent: () => import('./knowledge-base/knowledge-base.component').then(m => m.KnowledgeBaseComponent),
    canActivate: [AuthGuard, memberGuard]
  },
  // A signed-in user's own MCP servers and sign-ins to the agents' servers (the OAuth callback lands here); loaded on demand
  {
    path: 'mcp',
    loadComponent: () => import('./mcp/mcp.component').then(m => m.McpComponent),
    canActivate: [AuthGuard, memberGuard]
  },
  // The story of a chat (docs/stories.md); loaded on demand
  {
    path: 'story/:conversationId',
    loadComponent: () => import('./story/story.component').then(m => m.StoryComponent),
    canActivate: [AuthGuard, memberGuard]
  },
  { path: 'auth/callback', component: AuthCallbackComponent },
];

export function HttpLoaderFactory(http: HttpClient) {
  return new TranslateHttpLoader(http, './assets/i18n/', '.json');
}

@NgModule({
  declarations: [
    AppComponent,
    ChatUiComponent,
    ChatUiMessageComponent,
    AgentStepsComponent,
    ChatUiSummaryComponent,
    SideChatPanelComponent,
    StatusBarComponent,
    AuthCallbackComponent,
    LoginComponent,
  ],
  bootstrap: [AppComponent],
  imports: [
    BrowserModule,
    MatIconModule,
    MatInputModule,
    FormsModule,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatSidenavModule,
    MatListModule,
    MatProgressSpinnerModule,
    MatCardModule,
    MatDialogModule,
    MatExpansionModule,
    MatTooltipModule,
    MatMenuModule,
    CommonModule,
    ChatUiInputfieldComponent,
    ElicitationCardComponent,
    AnswerFilesComponent,
    SpeechPlayerComponent,
    ListenBarComponent,
    FileTileComponent,
    SystemPromptComponent,
    RouterModule.forRoot(routes),
    ServiceWorkerModule.register(
      'ngsw-worker.js', {
      enabled: !isDevMode(),
      registrationStrategy: 'registerWhenStable:30000'
    }),
    BrowserAnimationsModule,
    SidebarComponent,
    ConversationComponent,
    SettingsComponent,
    AudioMessageComponent,
    ModelPickerComponent,
    ModelSelectComponent,
    TranslateModule.forRoot({
      loader: {
        provide: TranslateLoader,
        useFactory: HttpLoaderFactory,
        deps: [HttpClient]
      }
    }),
    MarkdownModule.forRoot({
      markedOptions: {
        provide: MARKED_OPTIONS,
        useValue: {
          gfm: true,
          breaks: true,
        },
      },
    })
  ],
  providers: [
    provideHttpClient(withInterceptorsFromDi()),
    {
      provide: HTTP_INTERCEPTORS,
      useClass: AuthInterceptor,
      multi: true
    },
    {
      provide: HTTP_INTERCEPTORS,
      useClass: FamilyModeInterceptor,
      multi: true
    },
    provideAppInitializer(() => {
      const authService = inject(AuthService);
      return authService.initializeAuth();
    })
  ]
})
export class AppModule {
}
