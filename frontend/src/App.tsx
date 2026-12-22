import { useState } from 'react'
import { AddItemForm } from './components/AddItemForm'
import { AnswerView } from './components/AnswerView'
import { AskPanel } from './components/AskPanel'
import { ItemList } from './components/ItemList'
import { SourceList } from './components/SourceList'
import { useAsk } from './hooks/useAsk'
import { useItems } from './hooks/useItems'

// This screen has one list, one form and one question flow. Local state plus
// custom hooks are enough; Context or a state library would not buy sharing
// across pages because there is only one page.
export default function App() {
  const itemsState = useItems()
  const askState = useAsk()
  const [highlightedSource, setHighlightedSource] = useState<number | null>(null)

  return (
    <main className="layout">
      <header>
        <h1>AI Knowledge Inbox</h1>
        <p>Save notes and URLs, then ask questions over them.</p>
      </header>
      <AddItemForm
        adding={itemsState.adding}
        error={itemsState.addError}
        onAdd={itemsState.addItem}
      />
      <ItemList
        items={itemsState.items}
        loading={itemsState.loading}
        error={itemsState.error}
      />
      <AskPanel
        question={askState.question}
        loading={askState.loading}
        onQuestionChange={askState.setQuestion}
        onAsk={async () => {
          setHighlightedSource(null)
          await askState.ask()
        }}
      />
      <AnswerView
        answer={askState.answer}
        grounded={askState.grounded}
        loading={askState.loading}
        error={askState.error}
        onCitationClick={setHighlightedSource}
      />
      <SourceList
        sources={askState.sources}
        cited={askState.cited}
        highlighted={highlightedSource}
      />
    </main>
  )
}
