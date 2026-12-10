import type { Meta, StoryObj } from '@storybook/react-vite'

import { SelectionExample } from '@/stories/SelectionExample'

const meta = { title: 'Map/Selection scale', parameters: { layout: 'fullscreen' } } satisfies Meta
export default meta

/** Open explicitly rather than loading this dataset into every documentation iframe. */
export const LargeDataset: StoryObj = { render: () => <SelectionExample count={163_958} /> }
