import { Component, type ErrorInfo, type ReactNode } from 'react'
import { AlertTriangle, RotateCcw } from 'lucide-react'

interface ErrorBoundaryProps {
  children: ReactNode
}

interface ErrorBoundaryState {
  hasError: boolean
  message: string
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = {
    hasError: false,
    message: '',
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      message: error.message || 'An unexpected interface error occurred.',
    }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Unhandled React error:', error, info)
  }

  private handleReload = () => {
    this.setState({ hasError: false, message: '' })
    window.location.assign('/')
  }

  render() {
    if (this.state.hasError) {
      return (
        <main className="container section">
          <div className="surface surface-padded empty-state" role="alert">
            <span className="empty-icon" aria-hidden="true">
              <AlertTriangle size={22} />
            </span>
            <h1 className="empty-title">Something went wrong</h1>
            <p className="empty-text">{this.state.message}</p>
            <button
              id="error-boundary-reload"
              type="button"
              className="btn btn-primary"
              onClick={this.handleReload}
            >
              <RotateCcw size={16} aria-hidden="true" />
              Return Home
            </button>
          </div>
        </main>
      )
    }

    return this.props.children
  }
}
