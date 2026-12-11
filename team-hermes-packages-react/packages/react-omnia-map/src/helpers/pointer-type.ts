export type PointerType = 'mouse' | 'pen' | 'touch'

export function pointerTypeOf(native?: PointerEvent | MouseEvent | null): PointerType {
  const type = native && 'pointerType' in native ? native.pointerType : 'mouse'
  return type === 'pen' || type === 'touch' ? type : 'mouse'
}

export const pointerIdOf = (native?: PointerEvent | MouseEvent | null) =>
  native && 'pointerId' in native ? native.pointerId : undefined
