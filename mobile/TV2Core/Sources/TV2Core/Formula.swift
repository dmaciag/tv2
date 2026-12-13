import Foundation

/// Port of api/app/arithmetic/expression.py (value evaluation only).
public struct FormulaError: LocalizedError, Equatable {
    public let message: String
    public var errorDescription: String? { message }
}

public indirect enum FormulaNode: Sendable {
    case number(Double)
    case ticker(String)
    case multiply(FormulaNode, FormulaNode)
    case divide(FormulaNode, FormulaNode)
    case power(FormulaNode, Double)

    public var tickers: Set<String> {
        switch self {
        case .number: return []
        case .ticker(let symbol): return [symbol]
        case .multiply(let a, let b), .divide(let a, let b): return a.tickers.union(b.tickers)
        case .power(let base, _): return base.tickers
        }
    }

    public func value(_ env: [String: Double]) -> Double {
        switch self {
        case .number(let v): return v
        case .ticker(let symbol): return env[symbol] ?? .nan
        case .multiply(let a, let b): return a.value(env) * b.value(env)
        case .divide(let a, let b): return a.value(env) / b.value(env)
        case .power(let base, let exponent): return pow(base.value(env), exponent)
        }
    }
}

public enum Formula {
    public static func normalize(_ source: String) -> String {
        source.uppercased().components(separatedBy: .whitespacesAndNewlines).joined()
    }

    public static func parse(_ source: String) throws -> FormulaNode {
        var parser = Parser(tokens: try tokenize(source.uppercased()))
        return try parser.parse()
    }

    private enum Kind: Equatable {
        case number, ticker, symbol(Character)

        var name: String {
            switch self {
            case .number: return "num"
            case .ticker: return "ticker"
            case .symbol(let c): return String(c)
            }
        }
    }

    private struct Token {
        let kind: Kind
        let text: String
        let pos: Int
    }

    private static func isDigit(_ c: Character) -> Bool { c >= "0" && c <= "9" }
    private static func isLetter(_ c: Character) -> Bool { c >= "A" && c <= "Z" }

    private static func tokenize(_ source: String) throws -> [Token] {
        let chars = Array(source)
        var tokens: [Token] = []
        var i = 0

        /// `\d+(?:\.\d*)?|\.\d+`, returning the end index.
        func numberEnd(_ start: Int) -> Int? {
            var j = start
            while j < chars.count, isDigit(chars[j]) { j += 1 }
            if j > start {
                if j < chars.count, chars[j] == "." {
                    j += 1
                    while j < chars.count, isDigit(chars[j]) { j += 1 }
                }
                return j
            }
            if chars[start] == ".", start + 1 < chars.count, isDigit(chars[start + 1]) {
                j = start + 1
                while j < chars.count, isDigit(chars[j]) { j += 1 }
                return j
            }
            return nil
        }

        /// `\^?[A-Z][A-Z0-9.=\-]*`, returning the end index.
        func tickerEnd(_ start: Int) -> Int? {
            var j = start
            if chars[j] == "^" { j += 1 }
            guard j < chars.count, isLetter(chars[j]) else { return nil }
            j += 1
            while j < chars.count, isLetter(chars[j]) || isDigit(chars[j]) || ".=-".contains(chars[j]) { j += 1 }
            return j
        }

        while i < chars.count {
            let ch = chars[i]
            if ch.isWhitespace {
                i += 1
                continue
            }
            let operandBefore: Bool
            switch tokens.last?.kind {
            case .number, .ticker, .symbol(")"): operandBefore = true
            default: operandBefore = false
            }
            if "()*/-".contains(ch) || (ch == "^" && operandBefore) {
                tokens.append(Token(kind: .symbol(ch), text: String(ch), pos: i))
                i += 1
                continue
            }
            if let end = numberEnd(i) {
                tokens.append(Token(kind: .number, text: String(chars[i..<end]), pos: i))
                i = end
            } else if let end = tickerEnd(i) {
                tokens.append(Token(kind: .ticker, text: String(chars[i..<end]), pos: i))
                i = end
            } else {
                throw FormulaError(message: "Unexpected '\(ch)' at position \(i + 1)")
            }
        }
        return tokens
    }

    private struct Parser {
        let tokens: [Token]
        var i = 0

        var peek: Token? { i < tokens.count ? tokens[i] : nil }

        mutating func parse() throws -> FormulaNode {
            if tokens.isEmpty { throw FormulaError(message: "Formula is empty") }
            let node = try expression()
            if let tok = peek {
                throw FormulaError(message: "Unexpected '\(tok.text)' at position \(tok.pos + 1)")
            }
            return node
        }

        mutating func take(_ kind: Kind? = nil) throws -> Token {
            guard let tok = peek else { throw FormulaError(message: "Formula ends unexpectedly") }
            if let kind, tok.kind != kind {
                throw FormulaError(message: "Expected '\(kind.name)' at position \(tok.pos + 1), got '\(tok.text)'")
            }
            i += 1
            return tok
        }

        mutating func expression() throws -> FormulaNode {
            var node = try power()
            while let tok = peek, tok.kind == .symbol("*") || tok.kind == .symbol("/") {
                i += 1
                let right = try power()
                node = tok.kind == .symbol("*") ? .multiply(node, right) : .divide(node, right)
            }
            return node
        }

        mutating func power() throws -> FormulaNode {
            var node = try atom()
            if peek?.kind == .symbol("^") {
                i += 1
                var sign = 1.0
                if peek?.kind == .symbol("-") {
                    i += 1
                    sign = -1.0
                }
                let tok = try take(.number)
                node = .power(node, sign * (Double(tok.text) ?? .nan))
            }
            return node
        }

        mutating func atom() throws -> FormulaNode {
            let tok = try take()
            switch tok.kind {
            case .number: return .number(Double(tok.text) ?? .nan)
            case .ticker: return .ticker(Ticker.resolve(tok.text))
            case .symbol("("):
                let node = try expression()
                _ = try take(.symbol(")"))
                return node
            default:
                throw FormulaError(message: "Unexpected '\(tok.text)' at position \(tok.pos + 1)")
            }
        }
    }
}
