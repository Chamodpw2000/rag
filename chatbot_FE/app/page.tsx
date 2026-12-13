import { ChatInterface } from 'rag-ui-cpw'
import BrandMark from '@/components/BrandMark'
import Sidebar from '@/components/Sidebar'

const starterPrompts = [
  'What coverage does Carllm offer, and how is it priced?',
  'Which clients have signed contracts for Healthllm?',
  'Who founded Insurellm, and who leads it today?',
  'Summarize the Apex Reinsurance contract for Rellm',
]

export default function Home() {
  return (
    <div className="h-full flex">
      <Sidebar />

      <main className="flex-1 min-w-0 flex flex-col bg-canvas">
        {/* The sidebar holds the brand on large screens; small screens get a compact bar instead */}
        <header className="lg:hidden shrink-0 bg-navy-900 px-4 py-3">
          <BrandMark />
        </header>

        <div className="hidden lg:block shrink-0 px-8 pt-7 pb-4">
          <h1 className="text-2xl font-semibold tracking-tight text-navy-900">
            Ask anything about Insurellm
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Products, pricing, client contracts, people and company policy, answered from the knowledge base with sources.
          </p>
        </div>

        {/* min-h-0 lets the chat shrink to the remaining space so only its message list scrolls */}
        <div className="flex-1 min-h-0 px-0 pb-0 sm:px-4 sm:pb-4 lg:px-8 lg:pb-8">
          <ChatInterface
            endpoint="/api/chat"
            className="insurellm-chat"
            name="Insurellm Assistant"
            greeting="Hi, I'm the Insurellm Assistant. Ask me about our eight insurance platforms, client contracts, employees or company. I'll cite the documents behind every answer."
            placeholder="Ask about a product, contract, client or colleague…"
            starterPrompts={starterPrompts}
            maxHistoryMessages={20}
            theme={{
              primary: '#0d9488',
              primaryText: '#ffffff',
              background: '#ffffff',
              headerBackground: '#ffffff',
              inputAreaBackground: '#ffffff',
              inputBackground: '#f8fafc',
              text: '#0f172a',
              mutedText: '#64748b',
              border: '#e2e8f0',
              userBubble: '#0b1b33',
              userText: '#ffffff',
              assistantBubble: '#f1f5f9',
              assistantText: '#0f172a',
              errorBubble: '#fef2f2',
              errorText: '#991b1b',
              sourceBackground: '#ffffff',
              radius: '0.75rem',
              bubbleRadius: '1.125rem',
              fontFamily: 'var(--font-jakarta), system-ui, sans-serif',
              fontSize: '0.9375rem',
            }}
            labels={{ typing: 'Searching the knowledge base…', thinking: 'Reading the documents…', clear: 'New chat' }}
          />
        </div>
      </main>
    </div>
  )
}
