import Foundation

/// The short word lists behind next-word predictions.
@MainActor
extension AutocorrectEngine {
    /// Common sentence starters per language (Hex's own short lists), capitalised only if always.
    static func sentenceStarters(_ language: KeyboardLanguage) -> [String] {
        switch language {
        case .english: ["I", "the", "I'm"]
        case .spanish: ["yo", "el", "la"]
        case .german: ["ich", "das", "die"]
        case .french, .frenchCanadian, .frenchSwiss: ["je", "le", "la"]
        case .italian: ["io", "il", "la"]
        case .portuguese: ["eu", "o", "a"]
        case .polish: ["ja", "to", "nie"]
        case .czech, .slovak: language == .czech ? ["to", "já", "ale"] : ["to", "ja", "ale"]
        case .hungarian: ["ez", "én", "a"]
        case .dutch: ["ik", "het", "de"]
        case .romanian: ["eu", "nu", "am"]
        case .norwegian, .swedish: language == .norwegian ? ["jeg", "det", "vi"] : ["jag", "det", "vi"]
        case .finnish: ["minä", "se", "ei"]
        case .russian: ["я", "это", "мы"]
        case .ukrainian: ["я", "це", "ми"]
        case .greek: ["θα", "δεν", "το"]
        case .serbianLatin: ["ja", "to", "da"]
        case .korean: []
        }
    }

    /// Common first words of a clause, after a comma (Hex's own short lists).
    static func clauseStarters(_ language: KeyboardLanguage) -> [String] {
        switch language {
        case .english: ["I", "but", "and"]
        case .spanish: ["que", "pero", "y"]
        case .german: ["und", "aber", "ich"]
        case .french, .frenchCanadian, .frenchSwiss: ["et", "mais", "je"]
        case .italian: ["e", "ma", "che"]
        case .portuguese: ["e", "mas", "que"]
        case .polish: ["a", "ale", "że"]
        case .czech, .slovak: ["a", "ale", "že"]
        case .hungarian: ["és", "de", "hogy"]
        case .dutch: ["en", "maar", "dat"]
        case .romanian: ["și", "dar", "că"]
        case .norwegian, .swedish: language == .norwegian ? ["og", "men", "jeg"] : ["och", "men", "jag"]
        case .finnish: ["ja", "mutta", "että"]
        case .russian: ["и", "но", "что"]
        case .ukrainian: ["і", "але", "що"]
        case .greek: ["και", "αλλά", "που"]
        case .serbianLatin: ["i", "ali", "da"]
        case .korean: []
        }
    }

    /// The language's commonest words, for next-word slots the model can't fill.
    static func commonWords(_ language: KeyboardLanguage) -> [String] {
        switch language {
        case .english: ["the", "to", "and", "a", "I", "of"]
        case .spanish: ["de", "que", "y", "la", "el", "en"]
        case .german: ["und", "die", "der", "ich", "ist", "das"]
        case .french, .frenchCanadian, .frenchSwiss: ["de", "la", "et", "le", "je", "à"]
        case .italian: ["di", "e", "che", "la", "il", "a"]
        case .portuguese: ["de", "que", "e", "o", "a", "do"]
        case .polish: ["nie", "i", "w", "się", "na", "to"]
        case .czech, .slovak: ["a", language == .czech ? "se" : "sa", "je", "v", "na", "to"]
        case .hungarian: ["a", "az", "és", "hogy", "nem", "egy"]
        case .dutch: ["de", "en", "het", "van", "een", "ik"]
        case .romanian: ["de", "și", "în", "nu", "să", "la"]
        case .norwegian, .swedish: language == .norwegian ? ["og", "i", "det", "er", "på", "som"] : ["och", "i", "att", "det", "som", "en"]
        case .finnish: ["ja", "on", "ei", "se", "että", "ole"]
        case .russian: ["и", "в", "не", "на", "я", "что"]
        case .ukrainian: ["і", "в", "не", "на", "що", "я"]
        case .greek: ["και", "να", "το", "θα", "δεν", "η"]
        case .serbianLatin: ["i", "je", "da", "u", "se", "na"]
        case .korean: []
        }
    }
}
