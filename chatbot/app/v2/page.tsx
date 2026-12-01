import Button from '@/components/Button'
import ChatInterface from '@/components/ChatInterface'
import TitleBox from '@/components/TitleBox'
import React from 'react'

const v2 = () => {
  return (
    <div className="h-full flex flex-col">
        <div className="shrink-0">
            <Button text="Back" route="/" />
            <TitleBox title="Version 2" subtitle="Hybrid search + reranking on AWS" discription="Answers come from the knowledge base stored in Aurora PostgreSQL: vector and keyword search merged with RRF, reranked by Cohere Rerank 3.5, and answered by gpt-4.1-mini with citations. Expand a source under an answer to see the passage it came from." />
        </div>
        {/* min-h-0 lets the chat shrink to the remaining space so only its message list scrolls */}
        <div className="flex-1 min-h-0 mt-4">
            {/* Same-origin route: the server signs the request to the Lambda; no keys in the browser */}
            <ChatInterface
                endpoint="/api/chat"
                title="Insurellm Assistant"
                greeting="Hello! Ask me anything about Insurellm, its employees, products or contracts."
            />
        </div>
    </div>
  )
}

export default v2
