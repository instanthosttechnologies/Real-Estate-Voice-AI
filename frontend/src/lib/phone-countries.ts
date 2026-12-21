export interface PhoneCountry {
  code: string; // ISO 3166-1 alpha-2
  name: string;
  dialCode: string; // e.g. "+91"
  minDigits: number; // national significant digits min
  maxDigits: number; // national significant digits max
  placeholder: string;
}

/**
 * Complete international country & calling-code dataset (ITU-T E.164 / ISO 3166-1).
 * India (+91) is the default selection; shared calling codes (e.g. US/CA +1, RU/KZ +7)
 * are represented as distinct entries by ISO code.
 */
export const PHONE_COUNTRIES: PhoneCountry[] = [
  { code: "IN", name: "India", dialCode: "+91", minDigits: 10, maxDigits: 10, placeholder: "98765 43210" },
  { code: "AF", name: "Afghanistan", dialCode: "+93", minDigits: 9, maxDigits: 9, placeholder: "70 123 4567" },
  { code: "AX", name: "Aland Islands", dialCode: "+358", minDigits: 5, maxDigits: 12, placeholder: "41 2345678" },
  { code: "AL", name: "Albania", dialCode: "+355", minDigits: 8, maxDigits: 9, placeholder: "67 212 3456" },
  { code: "DZ", name: "Algeria", dialCode: "+213", minDigits: 8, maxDigits: 9, placeholder: "551 23 45 67" },
  { code: "AS", name: "American Samoa", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "684 733 1234" },
  { code: "AD", name: "Andorra", dialCode: "+376", minDigits: 6, maxDigits: 9, placeholder: "312 345" },
  { code: "AO", name: "Angola", dialCode: "+244", minDigits: 9, maxDigits: 9, placeholder: "923 123 456" },
  { code: "AI", name: "Anguilla", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "264 235 1234" },
  { code: "AG", name: "Antigua and Barbuda", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "268 464 1234" },
  { code: "AR", name: "Argentina", dialCode: "+54", minDigits: 10, maxDigits: 11, placeholder: "11 1234 5678" },
  { code: "AM", name: "Armenia", dialCode: "+374", minDigits: 8, maxDigits: 8, placeholder: "77 123456" },
  { code: "AW", name: "Aruba", dialCode: "+297", minDigits: 7, maxDigits: 7, placeholder: "560 1234" },
  { code: "AU", name: "Australia", dialCode: "+61", minDigits: 9, maxDigits: 9, placeholder: "412 345 678" },
  { code: "AT", name: "Austria", dialCode: "+43", minDigits: 4, maxDigits: 13, placeholder: "664 123456" },
  { code: "AZ", name: "Azerbaijan", dialCode: "+994", minDigits: 9, maxDigits: 9, placeholder: "40 123 45 67" },
  { code: "BS", name: "Bahamas", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "242 359 1234" },
  { code: "BH", name: "Bahrain", dialCode: "+973", minDigits: 8, maxDigits: 8, placeholder: "3600 1234" },
  { code: "BD", name: "Bangladesh", dialCode: "+880", minDigits: 10, maxDigits: 10, placeholder: "1812 345678" },
  { code: "BB", name: "Barbados", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "246 250 1234" },
  { code: "BY", name: "Belarus", dialCode: "+375", minDigits: 9, maxDigits: 9, placeholder: "29 491 19 11" },
  { code: "BE", name: "Belgium", dialCode: "+32", minDigits: 8, maxDigits: 9, placeholder: "470 12 34 56" },
  { code: "BZ", name: "Belize", dialCode: "+501", minDigits: 7, maxDigits: 7, placeholder: "622 1234" },
  { code: "BJ", name: "Benin", dialCode: "+229", minDigits: 8, maxDigits: 10, placeholder: "90 01 12 34" },
  { code: "BM", name: "Bermuda", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "441 370 1234" },
  { code: "BT", name: "Bhutan", dialCode: "+975", minDigits: 7, maxDigits: 8, placeholder: "17 12 34 56" },
  { code: "BO", name: "Bolivia", dialCode: "+591", minDigits: 8, maxDigits: 8, placeholder: "71234567" },
  { code: "BQ", name: "Bonaire, Sint Eustatius and Saba", dialCode: "+599", minDigits: 7, maxDigits: 7, placeholder: "318 1234" },
  { code: "BA", name: "Bosnia and Herzegovina", dialCode: "+387", minDigits: 8, maxDigits: 9, placeholder: "61 123 456" },
  { code: "BW", name: "Botswana", dialCode: "+267", minDigits: 7, maxDigits: 8, placeholder: "71 123 456" },
  { code: "BR", name: "Brazil", dialCode: "+55", minDigits: 10, maxDigits: 11, placeholder: "11 91234 5678" },
  { code: "IO", name: "British Indian Ocean Territory", dialCode: "+246", minDigits: 7, maxDigits: 7, placeholder: "380 1234" },
  { code: "VG", name: "British Virgin Islands", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "284 300 1234" },
  { code: "BN", name: "Brunei", dialCode: "+673", minDigits: 7, maxDigits: 7, placeholder: "712 3456" },
  { code: "BG", name: "Bulgaria", dialCode: "+359", minDigits: 7, maxDigits: 9, placeholder: "88 123 4567" },
  { code: "BF", name: "Burkina Faso", dialCode: "+226", minDigits: 8, maxDigits: 8, placeholder: "70 12 34 56" },
  { code: "BI", name: "Burundi", dialCode: "+257", minDigits: 8, maxDigits: 8, placeholder: "79 56 12 34" },
  { code: "KH", name: "Cambodia", dialCode: "+855", minDigits: 8, maxDigits: 9, placeholder: "91 234 567" },
  { code: "CM", name: "Cameroon", dialCode: "+237", minDigits: 9, maxDigits: 9, placeholder: "6 71 23 45 67" },
  { code: "CA", name: "Canada", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "416 555 0199" },
  { code: "CV", name: "Cape Verde", dialCode: "+238", minDigits: 7, maxDigits: 7, placeholder: "991 12 34" },
  { code: "KY", name: "Cayman Islands", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "345 323 1234" },
  { code: "CF", name: "Central African Republic", dialCode: "+236", minDigits: 8, maxDigits: 8, placeholder: "70 01 23 45" },
  { code: "TD", name: "Chad", dialCode: "+235", minDigits: 8, maxDigits: 8, placeholder: "63 01 23 45" },
  { code: "CL", name: "Chile", dialCode: "+56", minDigits: 8, maxDigits: 9, placeholder: "9 6123 4567" },
  { code: "CN", name: "China", dialCode: "+86", minDigits: 11, maxDigits: 11, placeholder: "131 2345 6789" },
  { code: "CX", name: "Christmas Island", dialCode: "+61", minDigits: 9, maxDigits: 9, placeholder: "412 345 678" },
  { code: "CC", name: "Cocos (Keeling) Islands", dialCode: "+61", minDigits: 9, maxDigits: 9, placeholder: "412 345 678" },
  { code: "CO", name: "Colombia", dialCode: "+57", minDigits: 10, maxDigits: 10, placeholder: "321 1234567" },
  { code: "KM", name: "Comoros", dialCode: "+269", minDigits: 7, maxDigits: 7, placeholder: "321 23 45" },
  { code: "CG", name: "Congo", dialCode: "+242", minDigits: 9, maxDigits: 9, placeholder: "06 123 4567" },
  { code: "CD", name: "Congo (DRC)", dialCode: "+243", minDigits: 9, maxDigits: 9, placeholder: "991 234 567" },
  { code: "CK", name: "Cook Islands", dialCode: "+682", minDigits: 5, maxDigits: 5, placeholder: "71 234" },
  { code: "CR", name: "Costa Rica", dialCode: "+506", minDigits: 8, maxDigits: 8, placeholder: "8312 3456" },
  { code: "CI", name: "Cote d'Ivoire", dialCode: "+225", minDigits: 10, maxDigits: 10, placeholder: "01 23 45 67 89" },
  { code: "HR", name: "Croatia", dialCode: "+385", minDigits: 8, maxDigits: 9, placeholder: "91 234 5678" },
  { code: "CU", name: "Cuba", dialCode: "+53", minDigits: 8, maxDigits: 8, placeholder: "5 1234567" },
  { code: "CW", name: "Curacao", dialCode: "+599", minDigits: 7, maxDigits: 8, placeholder: "9 518 1234" },
  { code: "CY", name: "Cyprus", dialCode: "+357", minDigits: 8, maxDigits: 8, placeholder: "96 123456" },
  { code: "CZ", name: "Czech Republic", dialCode: "+420", minDigits: 9, maxDigits: 9, placeholder: "601 123 456" },
  { code: "DK", name: "Denmark", dialCode: "+45", minDigits: 8, maxDigits: 8, placeholder: "32 12 34 56" },
  { code: "DJ", name: "Djibouti", dialCode: "+253", minDigits: 8, maxDigits: 8, placeholder: "77 83 10 01" },
  { code: "DM", name: "Dominica", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "767 225 1234" },
  { code: "DO", name: "Dominican Republic", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "809 234 5678" },
  { code: "EC", name: "Ecuador", dialCode: "+593", minDigits: 9, maxDigits: 9, placeholder: "99 123 4567" },
  { code: "EG", name: "Egypt", dialCode: "+20", minDigits: 9, maxDigits: 10, placeholder: "100 123 4567" },
  { code: "SV", name: "El Salvador", dialCode: "+503", minDigits: 8, maxDigits: 8, placeholder: "7012 3456" },
  { code: "GQ", name: "Equatorial Guinea", dialCode: "+240", minDigits: 9, maxDigits: 9, placeholder: "222 123 456" },
  { code: "ER", name: "Eritrea", dialCode: "+291", minDigits: 7, maxDigits: 7, placeholder: "7 123 456" },
  { code: "EE", name: "Estonia", dialCode: "+372", minDigits: 7, maxDigits: 8, placeholder: "5123 4567" },
  { code: "SZ", name: "Eswatini", dialCode: "+268", minDigits: 8, maxDigits: 8, placeholder: "7612 3456" },
  { code: "ET", name: "Ethiopia", dialCode: "+251", minDigits: 9, maxDigits: 9, placeholder: "91 123 4567" },
  { code: "FK", name: "Falkland Islands", dialCode: "+500", minDigits: 5, maxDigits: 5, placeholder: "51234" },
  { code: "FO", name: "Faroe Islands", dialCode: "+298", minDigits: 6, maxDigits: 6, placeholder: "211234" },
  { code: "FJ", name: "Fiji", dialCode: "+679", minDigits: 7, maxDigits: 7, placeholder: "701 2345" },
  { code: "FI", name: "Finland", dialCode: "+358", minDigits: 5, maxDigits: 12, placeholder: "41 2345678" },
  { code: "FR", name: "France", dialCode: "+33", minDigits: 9, maxDigits: 9, placeholder: "6 12 34 56 78" },
  { code: "GF", name: "French Guiana", dialCode: "+594", minDigits: 9, maxDigits: 9, placeholder: "694 20 12 34" },
  { code: "PF", name: "French Polynesia", dialCode: "+689", minDigits: 8, maxDigits: 8, placeholder: "87 12 34 56" },
  { code: "GA", name: "Gabon", dialCode: "+241", minDigits: 7, maxDigits: 8, placeholder: "06 03 12 34" },
  { code: "GM", name: "Gambia", dialCode: "+220", minDigits: 7, maxDigits: 7, placeholder: "301 2345" },
  { code: "GE", name: "Georgia", dialCode: "+995", minDigits: 9, maxDigits: 9, placeholder: "555 12 34 56" },
  { code: "DE", name: "Germany", dialCode: "+49", minDigits: 6, maxDigits: 13, placeholder: "1512 3456789" },
  { code: "GH", name: "Ghana", dialCode: "+233", minDigits: 9, maxDigits: 9, placeholder: "23 123 4567" },
  { code: "GI", name: "Gibraltar", dialCode: "+350", minDigits: 8, maxDigits: 8, placeholder: "57123456" },
  { code: "GR", name: "Greece", dialCode: "+30", minDigits: 10, maxDigits: 10, placeholder: "691 234 5678" },
  { code: "GL", name: "Greenland", dialCode: "+299", minDigits: 6, maxDigits: 6, placeholder: "22 12 34" },
  { code: "GD", name: "Grenada", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "473 403 1234" },
  { code: "GP", name: "Guadeloupe", dialCode: "+590", minDigits: 9, maxDigits: 9, placeholder: "690 00 12 34" },
  { code: "GU", name: "Guam", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "671 300 1234" },
  { code: "GT", name: "Guatemala", dialCode: "+502", minDigits: 8, maxDigits: 8, placeholder: "5123 4567" },
  { code: "GG", name: "Guernsey", dialCode: "+44", minDigits: 10, maxDigits: 10, placeholder: "7781 123456" },
  { code: "GN", name: "Guinea", dialCode: "+224", minDigits: 8, maxDigits: 9, placeholder: "601 12 34 56" },
  { code: "GW", name: "Guinea-Bissau", dialCode: "+245", minDigits: 7, maxDigits: 9, placeholder: "955 012 345" },
  { code: "GY", name: "Guyana", dialCode: "+592", minDigits: 7, maxDigits: 7, placeholder: "609 1234" },
  { code: "HT", name: "Haiti", dialCode: "+509", minDigits: 8, maxDigits: 8, placeholder: "34 10 1234" },
  { code: "HN", name: "Honduras", dialCode: "+504", minDigits: 8, maxDigits: 8, placeholder: "9123 4567" },
  { code: "HK", name: "Hong Kong", dialCode: "+852", minDigits: 8, maxDigits: 8, placeholder: "5123 4567" },
  { code: "HU", name: "Hungary", dialCode: "+36", minDigits: 8, maxDigits: 9, placeholder: "20 123 4567" },
  { code: "IS", name: "Iceland", dialCode: "+354", minDigits: 7, maxDigits: 7, placeholder: "611 1234" },
  { code: "ID", name: "Indonesia", dialCode: "+62", minDigits: 8, maxDigits: 12, placeholder: "812 345 678" },
  { code: "IR", name: "Iran", dialCode: "+98", minDigits: 10, maxDigits: 10, placeholder: "912 345 6789" },
  { code: "IQ", name: "Iraq", dialCode: "+964", minDigits: 10, maxDigits: 10, placeholder: "791 234 5678" },
  { code: "IE", name: "Ireland", dialCode: "+353", minDigits: 7, maxDigits: 9, placeholder: "85 012 3456" },
  { code: "IM", name: "Isle of Man", dialCode: "+44", minDigits: 10, maxDigits: 10, placeholder: "7924 123456" },
  { code: "IL", name: "Israel", dialCode: "+972", minDigits: 8, maxDigits: 9, placeholder: "50 234 5678" },
  { code: "IT", name: "Italy", dialCode: "+39", minDigits: 6, maxDigits: 11, placeholder: "312 345 6789" },
  { code: "JM", name: "Jamaica", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "876 210 1234" },
  { code: "JP", name: "Japan", dialCode: "+81", minDigits: 9, maxDigits: 11, placeholder: "90 1234 5678" },
  { code: "JE", name: "Jersey", dialCode: "+44", minDigits: 10, maxDigits: 10, placeholder: "7797 712345" },
  { code: "JO", name: "Jordan", dialCode: "+962", minDigits: 8, maxDigits: 9, placeholder: "7 9012 3456" },
  { code: "KZ", name: "Kazakhstan", dialCode: "+7", minDigits: 10, maxDigits: 10, placeholder: "771 000 9998" },
  { code: "KE", name: "Kenya", dialCode: "+254", minDigits: 9, maxDigits: 9, placeholder: "712 123456" },
  { code: "KI", name: "Kiribati", dialCode: "+686", minDigits: 5, maxDigits: 8, placeholder: "72001234" },
  { code: "XK", name: "Kosovo", dialCode: "+383", minDigits: 8, maxDigits: 9, placeholder: "43 201 234" },
  { code: "KW", name: "Kuwait", dialCode: "+965", minDigits: 8, maxDigits: 8, placeholder: "500 12345" },
  { code: "KG", name: "Kyrgyzstan", dialCode: "+996", minDigits: 9, maxDigits: 9, placeholder: "700 123 456" },
  { code: "LA", name: "Laos", dialCode: "+856", minDigits: 8, maxDigits: 10, placeholder: "20 23 123 456" },
  { code: "LV", name: "Latvia", dialCode: "+371", minDigits: 8, maxDigits: 8, placeholder: "21 234 567" },
  { code: "LB", name: "Lebanon", dialCode: "+961", minDigits: 7, maxDigits: 8, placeholder: "71 123 456" },
  { code: "LS", name: "Lesotho", dialCode: "+266", minDigits: 8, maxDigits: 8, placeholder: "5012 3456" },
  { code: "LR", name: "Liberia", dialCode: "+231", minDigits: 7, maxDigits: 9, placeholder: "77 012 3456" },
  { code: "LY", name: "Libya", dialCode: "+218", minDigits: 9, maxDigits: 9, placeholder: "91 2345678" },
  { code: "LI", name: "Liechtenstein", dialCode: "+423", minDigits: 7, maxDigits: 9, placeholder: "660 234 567" },
  { code: "LT", name: "Lithuania", dialCode: "+370", minDigits: 8, maxDigits: 8, placeholder: "612 34567" },
  { code: "LU", name: "Luxembourg", dialCode: "+352", minDigits: 6, maxDigits: 11, placeholder: "628 123 456" },
  { code: "MO", name: "Macau", dialCode: "+853", minDigits: 8, maxDigits: 8, placeholder: "6612 3456" },
  { code: "MG", name: "Madagascar", dialCode: "+261", minDigits: 9, maxDigits: 9, placeholder: "32 12 345 67" },
  { code: "MW", name: "Malawi", dialCode: "+265", minDigits: 7, maxDigits: 9, placeholder: "991 23 45 67" },
  { code: "MY", name: "Malaysia", dialCode: "+60", minDigits: 9, maxDigits: 10, placeholder: "12 345 6789" },
  { code: "MV", name: "Maldives", dialCode: "+960", minDigits: 7, maxDigits: 7, placeholder: "771 2345" },
  { code: "ML", name: "Mali", dialCode: "+223", minDigits: 8, maxDigits: 8, placeholder: "65 01 23 45" },
  { code: "MT", name: "Malta", dialCode: "+356", minDigits: 8, maxDigits: 8, placeholder: "9696 1234" },
  { code: "MH", name: "Marshall Islands", dialCode: "+692", minDigits: 7, maxDigits: 7, placeholder: "235 1234" },
  { code: "MQ", name: "Martinique", dialCode: "+596", minDigits: 9, maxDigits: 9, placeholder: "696 20 12 34" },
  { code: "MR", name: "Mauritania", dialCode: "+222", minDigits: 8, maxDigits: 8, placeholder: "22 12 34 56" },
  { code: "MU", name: "Mauritius", dialCode: "+230", minDigits: 7, maxDigits: 8, placeholder: "5251 2345" },
  { code: "YT", name: "Mayotte", dialCode: "+262", minDigits: 9, maxDigits: 9, placeholder: "639 01 23 45" },
  { code: "MX", name: "Mexico", dialCode: "+52", minDigits: 10, maxDigits: 10, placeholder: "222 123 4567" },
  { code: "FM", name: "Micronesia", dialCode: "+691", minDigits: 7, maxDigits: 7, placeholder: "350 1234" },
  { code: "MD", name: "Moldova", dialCode: "+373", minDigits: 8, maxDigits: 8, placeholder: "621 12 345" },
  { code: "MC", name: "Monaco", dialCode: "+377", minDigits: 8, maxDigits: 9, placeholder: "6 12 34 56 78" },
  { code: "MN", name: "Mongolia", dialCode: "+976", minDigits: 8, maxDigits: 8, placeholder: "8812 3456" },
  { code: "ME", name: "Montenegro", dialCode: "+382", minDigits: 8, maxDigits: 9, placeholder: "67 622 901" },
  { code: "MS", name: "Montserrat", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "664 492 3456" },
  { code: "MA", name: "Morocco", dialCode: "+212", minDigits: 9, maxDigits: 9, placeholder: "650 123456" },
  { code: "MZ", name: "Mozambique", dialCode: "+258", minDigits: 9, maxDigits: 9, placeholder: "82 123 4567" },
  { code: "MM", name: "Myanmar", dialCode: "+95", minDigits: 7, maxDigits: 10, placeholder: "9 212 3456" },
  { code: "NA", name: "Namibia", dialCode: "+264", minDigits: 8, maxDigits: 9, placeholder: "81 123 4567" },
  { code: "NR", name: "Nauru", dialCode: "+674", minDigits: 7, maxDigits: 7, placeholder: "555 1234" },
  { code: "NP", name: "Nepal", dialCode: "+977", minDigits: 10, maxDigits: 10, placeholder: "984 1234567" },
  { code: "NL", name: "Netherlands", dialCode: "+31", minDigits: 9, maxDigits: 9, placeholder: "6 12345678" },
  { code: "NC", name: "New Caledonia", dialCode: "+687", minDigits: 6, maxDigits: 6, placeholder: "75 12 34" },
  { code: "NZ", name: "New Zealand", dialCode: "+64", minDigits: 8, maxDigits: 10, placeholder: "21 123 4567" },
  { code: "NI", name: "Nicaragua", dialCode: "+505", minDigits: 8, maxDigits: 8, placeholder: "8123 4567" },
  { code: "NE", name: "Niger", dialCode: "+227", minDigits: 8, maxDigits: 8, placeholder: "93 12 34 56" },
  { code: "NG", name: "Nigeria", dialCode: "+234", minDigits: 10, maxDigits: 10, placeholder: "802 123 4567" },
  { code: "NU", name: "Niue", dialCode: "+683", minDigits: 4, maxDigits: 7, placeholder: "888 4012" },
  { code: "NF", name: "Norfolk Island", dialCode: "+672", minDigits: 6, maxDigits: 6, placeholder: "381234" },
  { code: "KP", name: "North Korea", dialCode: "+850", minDigits: 8, maxDigits: 10, placeholder: "192 123 4567" },
  { code: "MK", name: "North Macedonia", dialCode: "+389", minDigits: 8, maxDigits: 8, placeholder: "72 345 678" },
  { code: "MP", name: "Northern Mariana Islands", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "670 234 5678" },
  { code: "NO", name: "Norway", dialCode: "+47", minDigits: 8, maxDigits: 8, placeholder: "406 12 345" },
  { code: "OM", name: "Oman", dialCode: "+968", minDigits: 8, maxDigits: 8, placeholder: "9212 3456" },
  { code: "PK", name: "Pakistan", dialCode: "+92", minDigits: 10, maxDigits: 10, placeholder: "301 2345678" },
  { code: "PW", name: "Palau", dialCode: "+680", minDigits: 7, maxDigits: 7, placeholder: "620 1234" },
  { code: "PS", name: "Palestine", dialCode: "+970", minDigits: 9, maxDigits: 9, placeholder: "599 123 456" },
  { code: "PA", name: "Panama", dialCode: "+507", minDigits: 7, maxDigits: 8, placeholder: "6123 4567" },
  { code: "PG", name: "Papua New Guinea", dialCode: "+675", minDigits: 7, maxDigits: 8, placeholder: "7012 3456" },
  { code: "PY", name: "Paraguay", dialCode: "+595", minDigits: 9, maxDigits: 9, placeholder: "961 456789" },
  { code: "PE", name: "Peru", dialCode: "+51", minDigits: 9, maxDigits: 9, placeholder: "912 345 678" },
  { code: "PH", name: "Philippines", dialCode: "+63", minDigits: 10, maxDigits: 10, placeholder: "905 123 4567" },
  { code: "PL", name: "Poland", dialCode: "+48", minDigits: 9, maxDigits: 9, placeholder: "512 345 678" },
  { code: "PT", name: "Portugal", dialCode: "+351", minDigits: 9, maxDigits: 9, placeholder: "912 345 678" },
  { code: "PR", name: "Puerto Rico", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "787 234 5678" },
  { code: "QA", name: "Qatar", dialCode: "+974", minDigits: 8, maxDigits: 8, placeholder: "3312 3456" },
  { code: "RE", name: "Reunion", dialCode: "+262", minDigits: 9, maxDigits: 9, placeholder: "692 12 34 56" },
  { code: "RO", name: "Romania", dialCode: "+40", minDigits: 9, maxDigits: 9, placeholder: "712 034 567" },
  { code: "RU", name: "Russia", dialCode: "+7", minDigits: 10, maxDigits: 10, placeholder: "912 345 67 89" },
  { code: "RW", name: "Rwanda", dialCode: "+250", minDigits: 9, maxDigits: 9, placeholder: "720 123 456" },
  { code: "BL", name: "Saint Barthelemy", dialCode: "+590", minDigits: 9, maxDigits: 9, placeholder: "690 00 12 34" },
  { code: "SH", name: "Saint Helena", dialCode: "+290", minDigits: 4, maxDigits: 5, placeholder: "51234" },
  { code: "KN", name: "Saint Kitts and Nevis", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "869 765 2917" },
  { code: "LC", name: "Saint Lucia", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "758 284 5678" },
  { code: "MF", name: "Saint Martin", dialCode: "+590", minDigits: 9, maxDigits: 9, placeholder: "690 00 12 34" },
  { code: "PM", name: "Saint Pierre and Miquelon", dialCode: "+508", minDigits: 6, maxDigits: 6, placeholder: "55 12 34" },
  { code: "VC", name: "Saint Vincent and the Grenadines", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "784 430 1234" },
  { code: "WS", name: "Samoa", dialCode: "+685", minDigits: 5, maxDigits: 7, placeholder: "72 12345" },
  { code: "SM", name: "San Marino", dialCode: "+378", minDigits: 6, maxDigits: 10, placeholder: "66 66 12 12" },
  { code: "ST", name: "Sao Tome and Principe", dialCode: "+239", minDigits: 7, maxDigits: 7, placeholder: "981 2345" },
  { code: "SA", name: "Saudi Arabia", dialCode: "+966", minDigits: 9, maxDigits: 9, placeholder: "51 234 5678" },
  { code: "SN", name: "Senegal", dialCode: "+221", minDigits: 9, maxDigits: 9, placeholder: "70 123 45 67" },
  { code: "RS", name: "Serbia", dialCode: "+381", minDigits: 8, maxDigits: 9, placeholder: "60 1234567" },
  { code: "SC", name: "Seychelles", dialCode: "+248", minDigits: 7, maxDigits: 7, placeholder: "2 510 123" },
  { code: "SL", name: "Sierra Leone", dialCode: "+232", minDigits: 8, maxDigits: 8, placeholder: "25 123456" },
  { code: "SG", name: "Singapore", dialCode: "+65", minDigits: 8, maxDigits: 8, placeholder: "8123 4567" },
  { code: "SX", name: "Sint Maarten", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "721 520 5678" },
  { code: "SK", name: "Slovakia", dialCode: "+421", minDigits: 9, maxDigits: 9, placeholder: "912 123 456" },
  { code: "SI", name: "Slovenia", dialCode: "+386", minDigits: 8, maxDigits: 8, placeholder: "31 234 567" },
  { code: "SB", name: "Solomon Islands", dialCode: "+677", minDigits: 5, maxDigits: 7, placeholder: "74 21234" },
  { code: "SO", name: "Somalia", dialCode: "+252", minDigits: 7, maxDigits: 9, placeholder: "7 1123456" },
  { code: "ZA", name: "South Africa", dialCode: "+27", minDigits: 9, maxDigits: 9, placeholder: "71 123 4567" },
  { code: "KR", name: "South Korea", dialCode: "+82", minDigits: 9, maxDigits: 10, placeholder: "10 2000 0000" },
  { code: "SS", name: "South Sudan", dialCode: "+211", minDigits: 9, maxDigits: 9, placeholder: "977 123 456" },
  { code: "ES", name: "Spain", dialCode: "+34", minDigits: 9, maxDigits: 9, placeholder: "612 34 56 78" },
  { code: "LK", name: "Sri Lanka", dialCode: "+94", minDigits: 9, maxDigits: 9, placeholder: "71 234 5678" },
  { code: "SD", name: "Sudan", dialCode: "+249", minDigits: 9, maxDigits: 9, placeholder: "91 123 1234" },
  { code: "SR", name: "Suriname", dialCode: "+597", minDigits: 6, maxDigits: 7, placeholder: "741 2345" },
  { code: "SJ", name: "Svalbard and Jan Mayen", dialCode: "+47", minDigits: 8, maxDigits: 8, placeholder: "412 34 567" },
  { code: "SE", name: "Sweden", dialCode: "+46", minDigits: 7, maxDigits: 10, placeholder: "70 123 45 67" },
  { code: "CH", name: "Switzerland", dialCode: "+41", minDigits: 9, maxDigits: 9, placeholder: "78 123 45 67" },
  { code: "SY", name: "Syria", dialCode: "+963", minDigits: 8, maxDigits: 9, placeholder: "944 567 890" },
  { code: "TW", name: "Taiwan", dialCode: "+886", minDigits: 9, maxDigits: 9, placeholder: "912 345 678" },
  { code: "TJ", name: "Tajikistan", dialCode: "+992", minDigits: 9, maxDigits: 9, placeholder: "917 12 3456" },
  { code: "TZ", name: "Tanzania", dialCode: "+255", minDigits: 9, maxDigits: 9, placeholder: "621 234 567" },
  { code: "TH", name: "Thailand", dialCode: "+66", minDigits: 9, maxDigits: 9, placeholder: "81 234 5678" },
  { code: "TL", name: "Timor-Leste", dialCode: "+670", minDigits: 7, maxDigits: 8, placeholder: "7721 2345" },
  { code: "TG", name: "Togo", dialCode: "+228", minDigits: 8, maxDigits: 8, placeholder: "90 11 23 45" },
  { code: "TK", name: "Tokelau", dialCode: "+690", minDigits: 4, maxDigits: 4, placeholder: "7290" },
  { code: "TO", name: "Tonga", dialCode: "+676", minDigits: 5, maxDigits: 7, placeholder: "771 5123" },
  { code: "TT", name: "Trinidad and Tobago", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "868 291 1234" },
  { code: "TN", name: "Tunisia", dialCode: "+216", minDigits: 8, maxDigits: 8, placeholder: "20 123 456" },
  { code: "TR", name: "Turkey", dialCode: "+90", minDigits: 10, maxDigits: 10, placeholder: "501 234 56 78" },
  { code: "TM", name: "Turkmenistan", dialCode: "+993", minDigits: 8, maxDigits: 8, placeholder: "66 123456" },
  { code: "TC", name: "Turks and Caicos Islands", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "649 231 1234" },
  { code: "TV", name: "Tuvalu", dialCode: "+688", minDigits: 5, maxDigits: 6, placeholder: "901234" },
  { code: "UG", name: "Uganda", dialCode: "+256", minDigits: 9, maxDigits: 9, placeholder: "712 345678" },
  { code: "UA", name: "Ukraine", dialCode: "+380", minDigits: 9, maxDigits: 9, placeholder: "50 123 4567" },
  { code: "AE", name: "United Arab Emirates", dialCode: "+971", minDigits: 9, maxDigits: 9, placeholder: "50 123 4567" },
  { code: "GB", name: "United Kingdom", dialCode: "+44", minDigits: 10, maxDigits: 10, placeholder: "7400 123456" },
  { code: "US", name: "United States", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "415 555 2671" },
  { code: "UM", name: "United States Minor Outlying Islands", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "808 555 0199" },
  { code: "UY", name: "Uruguay", dialCode: "+598", minDigits: 8, maxDigits: 9, placeholder: "94 231 234" },
  { code: "VI", name: "U.S. Virgin Islands", dialCode: "+1", minDigits: 10, maxDigits: 10, placeholder: "340 642 1234" },
  { code: "UZ", name: "Uzbekistan", dialCode: "+998", minDigits: 9, maxDigits: 9, placeholder: "91 234 56 78" },
  { code: "VU", name: "Vanuatu", dialCode: "+678", minDigits: 5, maxDigits: 7, placeholder: "591 2345" },
  { code: "VA", name: "Vatican City", dialCode: "+39", minDigits: 6, maxDigits: 11, placeholder: "06 698 12345" },
  { code: "VE", name: "Venezuela", dialCode: "+58", minDigits: 10, maxDigits: 10, placeholder: "412 1234567" },
  { code: "VN", name: "Vietnam", dialCode: "+84", minDigits: 9, maxDigits: 10, placeholder: "91 234 56 78" },
  { code: "WF", name: "Wallis and Futuna", dialCode: "+681", minDigits: 6, maxDigits: 6, placeholder: "50 12 34" },
  { code: "EH", name: "Western Sahara", dialCode: "+212", minDigits: 9, maxDigits: 9, placeholder: "650 123456" },
  { code: "YE", name: "Yemen", dialCode: "+967", minDigits: 9, maxDigits: 9, placeholder: "712 345 678" },
  { code: "ZM", name: "Zambia", dialCode: "+260", minDigits: 9, maxDigits: 9, placeholder: "95 5123456" },
  { code: "ZW", name: "Zimbabwe", dialCode: "+263", minDigits: 9, maxDigits: 9, placeholder: "71 234 5678" },
];

export const DEFAULT_PHONE_COUNTRY: PhoneCountry = PHONE_COUNTRIES[0]; // India (+91)

const PRIMARY_COUNTRY_BY_DIAL: Record<string, string> = {
  "+1": "US",
  "+7": "RU",
  "+39": "IT",
  "+44": "GB",
  "+47": "NO",
  "+61": "AU",
  "+212": "MA",
  "+262": "RE",
  "+358": "FI",
  "+590": "GP",
  "+599": "CW",
};

const COUNTRIES_BY_DIAL_DESC = [...PHONE_COUNTRIES].sort((a, b) => {
  if (b.dialCode.length !== a.dialCode.length) {
    return b.dialCode.length - a.dialCode.length;
  }
  const primary = PRIMARY_COUNTRY_BY_DIAL[a.dialCode];
  if (primary) {
    if (a.code === primary) return -1;
    if (b.code === primary) return 1;
  }
  return a.name.localeCompare(b.name);
});

export function filterPhoneCountries(query: string): PhoneCountry[] {
  const q = query.trim().toLowerCase();
  if (!q) return PHONE_COUNTRIES;
  const qNoPlus = q.replace(/^\+/, "");
  return PHONE_COUNTRIES.filter(
    (c) =>
      c.name.toLowerCase().includes(q) ||
      c.code.toLowerCase() === q ||
      c.dialCode.toLowerCase().includes(q) ||
      (qNoPlus.length > 0 && c.dialCode.slice(1).startsWith(qNoPlus))
  );
}

/**
 * Parses pasted or typed phone input. If the input starts with `+` or `00`
 * (or contains a duplicate calling code prefix like `+91+91`), it detects
 * the matching country and returns the national digits without duplicate codes.
 */
export function parsePastedPhoneInput(
  rawInput: string,
  currentCountry: PhoneCountry
): { country: PhoneCountry; nationalDigits: string } {
  const trimmed = String(rawInput || "").trim();
  const collapsed = trimmed
    .replace(/^\s*(\+\d{1,4})\s*\1\b/, "$1")
    .replace(/^\s*00/, "+");

  if (collapsed.startsWith("+")) {
    const plusDigits = "+" + collapsed.slice(1).replace(/\D/g, "");
    // Match longest dial code first; prefer currentCountry when dial codes tie (e.g. +1 US/CA)
    const matchingPrefix = COUNTRIES_BY_DIAL_DESC.find((c) =>
      plusDigits.startsWith(c.dialCode)
    );
    if (matchingPrefix) {
      const targetCountry =
        currentCountry.dialCode === matchingPrefix.dialCode
          ? currentCountry
          : matchingPrefix;
      let national = plusDigits.slice(targetCountry.dialCode.length);
      // Strip accidental repeated dial code immediately after the first one (e.g. +91+919876543210)
      const dialDigits = targetCountry.dialCode.slice(1);
      if (
        national.startsWith(dialDigits) &&
        national.length - dialDigits.length >= targetCountry.minDigits
      ) {
        national = national.slice(dialDigits.length);
      }
      return { country: targetCountry, nationalDigits: national };
    }
  }

  let digits = trimmed.replace(/\D/g, "");
  const dialDigits = currentCountry.dialCode.slice(1);
  // Strip repeated country code if pasted without leading + (e.g. 919876543210 for India)
  if (
    digits.startsWith(dialDigits) &&
    digits.length - dialDigits.length >= currentCountry.minDigits &&
    digits.length > currentCountry.maxDigits
  ) {
    digits = digits.slice(dialDigits.length);
  }
  return { country: currentCountry, nationalDigits: digits };
}

export function validateInternationalPhone(
  country: PhoneCountry,
  nationalInput: string
): { valid: boolean; e164: string; error: string | null } {
  const digits = String(nationalInput || "").replace(/\D/g, "");
  // Strip single leading trunk '0' when user types e.g. 07400 123456 for UK or 090-1234-5678 for Japan
  const dialDigits = country.dialCode.slice(1);
  let normalizedNational = digits;
  if (
    normalizedNational.startsWith("0") &&
    normalizedNational.length - 1 >= country.minDigits &&
    normalizedNational.length > country.minDigits
  ) {
    normalizedNational = normalizedNational.slice(1);
  }
  // Prevent accidental duplicate dial code prefix inside national field
  if (
    normalizedNational.startsWith(dialDigits) &&
    normalizedNational.length > country.maxDigits &&
    normalizedNational.length - dialDigits.length >= country.minDigits
  ) {
    normalizedNational = normalizedNational.slice(dialDigits.length);
  }

  if (!normalizedNational) {
    return { valid: false, e164: "", error: null };
  }

  const e164 = `${country.dialCode}${normalizedNational}`;
  const totalDigits = dialDigits.length + normalizedNational.length;

  if (
    normalizedNational.length < country.minDigits ||
    normalizedNational.length > country.maxDigits
  ) {
    const rangeLabel =
      country.minDigits === country.maxDigits
        ? `${country.minDigits} digits`
        : `${country.minDigits}-${country.maxDigits} digits`;
    return {
      valid: false,
      e164: "",
      error: `Enter a valid ${country.name} (${country.dialCode}) number (${rangeLabel}).`,
    };
  }

  if (totalDigits < 7 || totalDigits > 15) {
    return {
      valid: false,
      e164: "",
      error: "International phone numbers must contain 7 to 15 digits total.",
    };
  }

  return { valid: true, e164, error: null };
}
