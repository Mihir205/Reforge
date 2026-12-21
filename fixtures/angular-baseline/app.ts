import { CommonModule } from '@angular/common';
import { Component, inject, InjectionToken } from '@angular/core';

export const READY = new InjectionToken<boolean>('ready');

class Model {
  ready = inject(READY);
  user = this.ready ? { name: 'Ada' } : null;
  items = [{ id: 1, visible: false }, { id: 2, visible: true }];
  key(index: number, item: { id: number }) { return item.id; }
}

@Component({ selector: 'app-root', imports: [CommonModule], templateUrl: './before.html' })
export class Before extends Model {}

@Component({ selector: 'app-root', host: { 'data-example': 'after' }, imports: [CommonModule], templateUrl: './after.html' })
export class After extends Model {}

@Component({ selector: 'app-root', host: { 'data-example': 'automatic' }, imports: [CommonModule], templateUrl: './automatic.html' })
export class Automatic extends Model {}
