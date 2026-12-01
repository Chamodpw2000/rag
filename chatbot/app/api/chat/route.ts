// Server-side proxy: Browser -> this route -> Lambda Function URL (AuthType AWS_IAM).
//
// The browser never talks to AWS and never sees credentials. This route signs each request with
// AWS Signature V4 using the keys of the IAM user "insurellm-rag-invoker", which may ONLY invoke the
// chat function. The Lambda's own IAM role does everything else (secrets, Aurora, Bedrock).
//
// Environment (chatbot/.env.local - server-only, so NOT prefixed with NEXT_PUBLIC_):
//   CHAT_API_URL               https://<id>.lambda-url.us-east-1.on.aws
//   CHAT_API_ACCESS_KEY_ID     access key of insurellm-rag-invoker
//   CHAT_API_SECRET_ACCESS_KEY secret of insurellm-rag-invoker
//   CHAT_API_REGION            us-east-1 (default)
import { AwsClient } from 'aws4fetch'

export const runtime = 'nodejs'

const MAX_BODY_BYTES = 100_000 // the API itself caps a message at 2,000 chars and 20 history items

export async function POST(request: Request) {
  const url = process.env.CHAT_API_URL
  const accessKeyId = process.env.CHAT_API_ACCESS_KEY_ID
  const secretAccessKey = process.env.CHAT_API_SECRET_ACCESS_KEY
  if (!url || !accessKeyId || !secretAccessKey) {
    console.error('Chat API is not configured: set CHAT_API_URL, CHAT_API_ACCESS_KEY_ID, CHAT_API_SECRET_ACCESS_KEY')
    return Response.json({ error: 'Chat service is not configured' }, { status: 500 })
  }

  const body = await request.text()
  if (body.length > MAX_BODY_BYTES) {
    return Response.json({ error: 'Request too large' }, { status: 413 })
  }

  const aws = new AwsClient({
    accessKeyId,
    secretAccessKey,
    region: process.env.CHAT_API_REGION ?? 'us-east-1',
    service: 'lambda',
  })

  let upstream: Response
  try {
    upstream = await aws.fetch(new URL('/chat/stream', url), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
      signal: request.signal, // stop the Lambda call if the user leaves the page
    })
  } catch (err) {
    console.error('Chat API request failed', err)
    return Response.json({ error: 'Chat service unavailable' }, { status: 502 })
  }

  if (!upstream.ok || !upstream.body) {
    // 403 = signing/permission problem, 422 = invalid request (too long, bad history), 5xx = Lambda error
    console.error('Chat API returned', upstream.status, await upstream.text().catch(() => ''))
    const status = upstream.status === 422 ? 422 : 502
    return Response.json({ error: 'Chat service error' }, { status })
  }

  // Pass the server-sent event stream straight through to the browser.
  return new Response(upstream.body, {
    headers: {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache, no-transform',
      'X-Accel-Buffering': 'no',
    },
  })
}
