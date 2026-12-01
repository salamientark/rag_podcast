'use server';

import { generateText, type UIMessage } from 'ai';
import { auth } from '@/app/(auth)/auth';
import {
  deleteMessagesByChatIdAfterTimestamp,
  getChatById,
  getMessageById,
  updateChatVisiblityById,
} from '@/lib/db/queries';
import type { VisibilityType } from '@/components/visibility-selector';
import { myProvider } from '@/lib/ai/providers';
import { ChatSDKError } from '@/lib/errors';

const VISIBILITY_TYPES: readonly VisibilityType[] = ['private', 'public'];

/**
 * Server actions are public HTTP endpoints: each one must check the session
 * and that the chat belongs to the caller before touching the database.
 *
 * @returns false when the chat does not exist yet (nothing to act on).
 */
async function assertChatOwner(chatId: string): Promise<boolean> {
  const session = await auth();

  if (!session?.user?.id) {
    throw new ChatSDKError('unauthorized:chat');
  }

  const chat = await getChatById({ id: chatId });

  if (!chat) {
    return false;
  }

  if (chat.userId !== session.user.id) {
    throw new ChatSDKError('forbidden:chat');
  }

  return true;
}

export async function generateTitleFromUserMessage({
  message,
}: {
  message: UIMessage;
}): Promise<string> {
  const session = await auth();

  if (!session?.user?.id) {
    throw new ChatSDKError('unauthorized:chat');
  }

  const { text: title } = await generateText({
    model: myProvider.languageModel('title-model'),
    system: `You are generating titles for a chat with a podcast AI assistant.
    - Generate a short, concise title based on the user's first message.
    - The title should capture the main topic of the question.
    - Keep it under 80 characters.
    - Do not use quotes or colons.
    - Example: If a user asks "What were the key takeaways from the most recent episode?", a good title would be "Recent Episode Takeaways".`,
    prompt: JSON.stringify(message),
    temperature: 0.3,
  });

  return title;
}

export async function deleteTrailingMessages({
  id,
}: {
  id: string;
}): Promise<void> {
  const session = await auth();

  if (!session?.user?.id) {
    throw new ChatSDKError('unauthorized:chat');
  }

  const [message] = await getMessageById({ id });

  // Unknown message, or a message whose chat is gone: nothing to delete.
  if (!message || !(await assertChatOwner(message.chatId))) {
    return;
  }

  await deleteMessagesByChatIdAfterTimestamp({
    chatId: message.chatId,
    timestamp: message.createdAt,
  });
}

export async function updateChatVisibility({
  chatId,
  visibility,
}: {
  chatId: string;
  visibility: VisibilityType;
}): Promise<void> {
  if (!VISIBILITY_TYPES.includes(visibility)) {
    throw new ChatSDKError('bad_request:chat');
  }

  // A new chat has no row until its first message; the visibility chosen
  // before that is sent with the message itself.
  if (!(await assertChatOwner(chatId))) {
    return;
  }

  await updateChatVisiblityById({ chatId, visibility });
}
