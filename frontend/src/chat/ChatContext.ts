import { createContext, useContext } from 'react'
import type { Turn } from './types'

interface Chat {
  turns: Turn[]
  busy: boolean
  send: (message: string, choice?: number) => Promise<void>
  reset: () => void
}

export const ChatContext = createContext<Chat | null>(null)

export function useChat(): Chat {
  const chat = useContext(ChatContext)
  if (!chat) throw new Error('useChat, ChatProvider içinde kullanılmalı')
  return chat
}
