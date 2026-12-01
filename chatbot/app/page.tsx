import ChatInterface from '@/components/ChatInterface'
import TitleBox from '@/components/TitleBox'

export default function Home() {
  return (
    <div className="h-full flex flex-col">
      <div className="shrink-0">
        <TitleBox
          title="Insurellm Assistant"
          subtitle="Ask about Insurellm's products, employees, contracts and clients."
          discription="Every answer comes from the company knowledge base. Expand a source under an answer to see the passage it is based on."
        />
      </div>
      {/* min-h-0 lets the chat shrink to the remaining space so only its message list scrolls */}
      <div className="flex-1 min-h-0 mt-4">
        {/* Same-origin route: the server signs the request to the chat API; no keys in the browser */}
        <ChatInterface
          endpoint="/api/chat"
          title="Chat"
          greeting="Hello! Ask me anything about Insurellm, its employees, products or contracts."
        />
      </div>
    </div>
  )
}
