// Server-side proxy: Browser -> this route -> Lambda Function URL (AuthType AWS_IAM).
// Same backend as ../chatbot: rag-ui-cpw's proxy signs each request with AWS SigV4 using the keys of
// the IAM user "insurellm-rag-invoker" and streams the SSE answer back. Keys never reach the browser.
//
// Environment (chatbotv2/.env.local, server-only):
//   CHAT_API_URL               https://<id>.lambda-url.us-east-1.on.aws
//   CHAT_API_ACCESS_KEY_ID     access key of insurellm-rag-invoker
//   CHAT_API_SECRET_ACCESS_KEY secret of insurellm-rag-invoker
//   CHAT_API_REGION            us-east-1 (default)
import { createChatProxy } from 'rag-ui-cpw/server'

export const runtime = 'nodejs'

const baseUrl = process.env.CHAT_API_URL

// An empty URL or key makes the proxy answer 500 "Chat service is not configured".
export const POST = createChatProxy({
  upstreamUrl: baseUrl ? new URL('/chat/stream', baseUrl).toString() : '',
  awsSigV4: {
    accessKeyId: process.env.CHAT_API_ACCESS_KEY_ID ?? '',
    secretAccessKey: process.env.CHAT_API_SECRET_ACCESS_KEY ?? '',
    region: process.env.CHAT_API_REGION ?? 'us-east-1',
  },
})
