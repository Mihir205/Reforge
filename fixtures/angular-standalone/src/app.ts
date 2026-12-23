import {TITLE} from './title';
import {Component, NgModule, inject} from '@angular/core';
import {BrowserModule} from '@angular/platform-browser';
import {RouterModule} from '@angular/router';
import {FeatureModule} from './feature';

@Component({standalone: false, selector: 'app-root', template: '<app-child />{{ title }}'})
export class App {
  title = inject(TITLE);
}

@NgModule({
  imports: [BrowserModule, FeatureModule, RouterModule.forRoot([
    {path: 'lazy', loadComponent: () => import('./lazy').then(m => m.Lazy)}
  ])],
  declarations: [App],
  providers: [{provide: TITLE, useValue: 'Reforge'}],
  bootstrap: [App]
})
export class AppModule {}
