declare module 'd3-selection' {
  export interface Selection<GElement extends Element> {
    call<TArgs extends unknown[]>(callback: (selection: Selection<GElement>, ...args: TArgs) => void, ...args: TArgs): this;
    on(typenames: string, listener: unknown): this;
    style(name: string, value: string | null): this;
    /** Added by d3-transition, which d3-zoom loads. */
    transition(): Transition<GElement>;
  }

  export interface Transition<GElement extends Element> extends Selection<GElement> {
    duration(milliseconds: number): this;
  }

  export function select<GElement extends Element>(node: GElement): Selection<GElement>;
}

declare module 'd3-drag' {
  import type { Selection } from 'd3-selection';

  export interface DragBehavior<GElement extends Element, Datum> {
    (selection: Selection<GElement>, ...args: unknown[]): void;
    container(container: () => Element): this;
    subject(subject: () => { x: number; y: number }): this;
    clickDistance(distance: number): this;
    on(
      typenames: string,
      listener: ((event: { x: number; y: number; sourceEvent?: Event }) => void) | null,
    ): this;
  }

  export function drag<GElement extends Element, Datum>(): DragBehavior<GElement, Datum>;
}

declare module 'd3-zoom' {
  import type { Selection } from 'd3-selection';

  export interface ZoomTransform {
    k: number;
    x: number;
    y: number;
    translate(x: number, y: number): ZoomTransform;
    scale(k: number): ZoomTransform;
    toString(): string;
  }

  export interface ZoomBehavior<GElement extends Element> {
    (selection: Selection<GElement>, ...args: unknown[]): void;
    scaleExtent(extent: [number, number]): this;
    on(typenames: string, listener: ((event: { transform: ZoomTransform }) => void) | null): this;
    transform(selection: Selection<GElement>, transform: ZoomTransform): void;
  }

  export const zoomIdentity: ZoomTransform;
  export function zoom<GElement extends Element>(): ZoomBehavior<GElement>;
}
