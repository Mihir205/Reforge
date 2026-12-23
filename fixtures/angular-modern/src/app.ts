import {Component, EventEmitter, Injectable, Input, Output, ViewChild} from '@angular/core';

@Injectable({providedIn: 'root'})
export class Scope { name = 'root'; }

@Component({
  selector: 'app-child',
  providers: [{provide: Scope, useValue: {name: 'local'}}],
  templateUrl: './child.html'
})
export class Child {
  @Input() label = '';
  @Output() picked = new EventEmitter<number>();
  #count = 0;

  constructor(public scope: Scope) {}

  choose() {
    this.#count++;
    this.picked.emit(this.#count);
  }
}

@Component({
  selector: 'app-root',
  imports: [Child],
  template: '<app-child [label]="title" (picked)="total = $event" /><span>{{ total }}</span>'
})
export class App {
  title = 'Hello';
  total = 0;
  @ViewChild(Child) child?: Child;
  ngAfterViewInit() {
    if (!this.child) throw new Error('Child missing at view initialization');
  }
}
