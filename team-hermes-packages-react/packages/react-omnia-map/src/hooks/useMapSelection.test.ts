import { renderHook } from '@testing-library/react'
import { describe, expect, it } from 'vite-plus/test'

import { useMapSelection } from '@/hooks/useMapSelection'

describe('useMapSelection', () => {
  it('keeps the same actions across renders', () => {
    const { result, rerender } = renderHook(({ layers }) => useMapSelection(null, { layers }), {
      initialProps: { layers: [] },
    })
    const { draw, pan, cancel, clear, select } = result.current

    rerender({ layers: [] })

    expect(result.current).toMatchObject({ draw, pan, cancel, clear, select })
  })
})
