import {Component, NgModule} from '@angular/core';

@Component({standalone: false, selector: 'app-child', template: '<b>Child</b>'})
export class Child {}

@NgModule({declarations: [Child], exports: [Child]})
export class FeatureModule {}
