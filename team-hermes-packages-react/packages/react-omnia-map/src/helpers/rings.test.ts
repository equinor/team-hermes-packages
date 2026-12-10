import { describe, expect, it } from 'vite-plus/test'

import { ringsContain } from '@/helpers/rings'

describe('ringsContain', () => {
  it('treats holes as outside and both loops of a crossing outline as inside', () => {
    const withHole = [
      [
        [0, 0],
        [0, 10],
        [10, 10],
        [10, 0],
      ],
      [
        [4, 4],
        [6, 4],
        [6, 6],
        [4, 6],
      ],
    ]
    expect(ringsContain(withHole, 2, 2)).toBe(true)
    expect(ringsContain(withHole, 5, 5)).toBe(false)
    expect(ringsContain(withHole, 12, 5)).toBe(false)
    const bowTie = [
      [
        [0, 0],
        [10, 10],
        [10, 0],
        [0, 10],
      ],
    ]
    expect([ringsContain(bowTie, 2, 5), ringsContain(bowTie, 8, 5), ringsContain(bowTie, 5, 2)]).toEqual([
      true,
      true,
      false,
    ])
  })
})
