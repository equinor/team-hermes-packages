import type { Meta, StoryObj } from '@storybook/react-vite'

import { OmniaMapToolbar } from '@/components/OmniaMapToolbar/OmniaMapToolbar'
import { SelectionExample } from '@/stories/SelectionExample'

const meta = {
  title: 'Map/OmniaMapToolbar',
  component: OmniaMapToolbar,
  parameters: { layout: 'fullscreen' },
} satisfies Meta<typeof OmniaMapToolbar>
export default meta

export const Selection: StoryObj = { render: () => <SelectionExample /> }
export const MixedLayers: StoryObj = { render: () => <SelectionExample graphics /> }
export const HideWebMapLayers: StoryObj = { render: () => <SelectionExample hideWebMapLayers /> }
