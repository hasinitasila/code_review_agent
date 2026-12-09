import { createContext, useContext } from 'react'

export const ReviewContext = createContext(null)

export function useReviewContext() {
  const ctx = useContext(ReviewContext)
  if (!ctx) {
    throw new Error('useReviewContext must be used inside a ReviewProvider')
  }
  return ctx
}
