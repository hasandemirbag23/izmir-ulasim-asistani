import type { Answer, ChatOption, Diagnostics } from '../chat/types'
import { kindOf } from '../format'
import { StationHint } from '../pages/SearchPage'
import { ResultCard } from './ResultCard'

interface Props {
  answer: Answer
  onChoose?: (name: string, id: number) => void
  onRetry?: () => void
}

/** Sonuç kartı veritabanından gelir gelmez, modelin cümlesi beklenmeden gösterilir. */
export function AnswerView({ answer, onChoose, onRetry }: Props) {
  const { text, step, result, options, diagnostics, failed } = answer
  return (
    <div className="answer">
      {text && <p className={failed ? 'answer__text answer__text--failed' : 'answer__text'}>{text}</p>}
      {step && (
        <p className="answer__step" role="status">
          {step}
        </p>
      )}
      {failed && onRetry && (
        <button type="button" onClick={onRetry}>
          Yeniden sor
        </button>
      )}
      {result && <ResultCard result={result} />}
      {options && (
        <ol className="options">
          {options.map((option, index) => (
            <li key={option.id}>
              <button
                type="button"
                disabled={!onChoose}
                onClick={() => onChoose?.(optionName(option), option.id)}
              >
                <span className="options__number">{index + 1}</span>
                <strong>{optionName(option)}</strong>
                {'lat' in option ? (
                  <StationHint station={option} />
                ) : (
                  <small>
                    {kindOf(option.route_type).name}: {option.long_name}
                  </small>
                )}
              </button>
            </li>
          ))}
        </ol>
      )}
      {diagnostics && <HowFound answer={answer} diagnostics={diagnostics} />}
    </div>
  )
}

const optionName = (option: ChatOption) => ('lat' in option ? option.name : option.label)

const ms = (value: number) =>
  value >= 1000 ? `${(value / 1000).toFixed(1).replace('.', ',')} sn` : `${Math.round(value)} ms`

/** Cevabın nasıl bulunduğu: seçilen fonksiyon, çalışan sorgular ve süreler. */
function HowFound({ answer, diagnostics }: { answer: Answer; diagnostics: Diagnostics }) {
  const { timings, queries } = diagnostics
  return (
    <details className="how">
      <summary>{ms(timings.total_ms ?? 0)} sürdü, nasıl bulundu?</summary>
      <dl>
        {timings.select_tool_ms !== undefined && (
          <div>
            <dt>Model soruyu anladı</dt>
            <dd>{ms(timings.select_tool_ms)}</dd>
          </div>
        )}
        {answer.tool && (
          <div>
            <dt>Seçtiği fonksiyon</dt>
            <dd>
              <code>
                {answer.tool.name}(
                {Object.entries(answer.tool.arguments)
                  .map(([key, value]) => `${key}: ${String(value)}`)
                  .join(', ')}
                )
              </code>
            </dd>
          </div>
        )}
        <div>
          <dt>Veritabanı, {queries.length} sorgu</dt>
          <dd>{ms(timings.db_ms ?? 0)}</dd>
        </div>
        {queries.map((query, index) => (
          <div key={index} className="how__query">
            <dt>
              <code>{query.name}</code>, {query.rows} satır
            </dt>
            <dd>{String(query.ms).replace('.', ',')} ms</dd>
          </div>
        ))}
        {timings.write_answer_ms !== undefined && (
          <div>
            <dt>Model cümleyi yazdı</dt>
            <dd>{ms(timings.write_answer_ms)}</dd>
          </div>
        )}
      </dl>
    </details>
  )
}
