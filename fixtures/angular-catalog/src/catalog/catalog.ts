import { Component } from '@angular/core';
import { CommonModule } from '@angular/common';

@Component({
  selector: 'catalog-root',
  imports: [CommonModule],
  templateUrl: './views/products.html'
})
export class Catalog {
  products = [{ name: 'Pen', available: true }, { name: 'Ink', available: false }];
}
