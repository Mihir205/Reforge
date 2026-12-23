import {importProvidersFrom} from '@angular/core';
import {bootstrapApplication} from '@angular/platform-browser';
import {RouterModule} from '@angular/router';
import {HTTP_INTERCEPTORS, HttpClientModule, HttpResponse} from '@angular/common/http';
import {of} from 'rxjs';
import {App} from './app';

bootstrapApplication(App, {
  providers: [
    importProvidersFrom(RouterModule.forRoot([{path: 'child', component: App}])),
    importProvidersFrom(HttpClientModule),
    {provide: HTTP_INTERCEPTORS, multi: true, useValue: {
      intercept: () => of(new HttpResponse({body: 'intercepted'}))
    }}
  ]
});
